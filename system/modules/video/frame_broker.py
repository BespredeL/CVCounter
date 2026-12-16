# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Bounded, non-blocking fan-out of frames from existing camera counters."""
from __future__ import annotations

import multiprocessing
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from system.modules.contracts import ExecutionMode, FrameDeliveryPolicy, FramePacket


@dataclass
class _Subscription:
    module_id: str
    frames: Any
    policy: FrameDeliveryPolicy
    max_fps: float
    camera_ids: frozenset[str] | None
    last_sent: float = 0.0
    delivered: int = 0
    dropped: int = 0


class FrameBroker:
    """Fan out snapshots to bounded per-module queues without waiting for consumers.

    The broker never opens a video source. CounterLoop publishes frames obtained from
    its existing VideoStreamManager. Consumers must treat packet.frame as read-only.
    """

    def __init__(self) -> None:
        self._subscriptions: dict[str, _Subscription] = {}
        self._sequences: dict[str, int] = {}
        self._lock = threading.RLock()

    def subscribe(
            self,
            module_id: str,
            *,
            execution: ExecutionMode | str = ExecutionMode.PROCESS,
            policy: FrameDeliveryPolicy | str = FrameDeliveryPolicy.LATEST,
            max_queue_size: int = 2,
            max_fps: float = 0.0,
            camera_ids: list[str] | tuple[str, ...] | None = None,
    ) -> Any:
        """Create a bounded queue and return its consumer endpoint."""
        mode = ExecutionMode(execution)
        delivery = FrameDeliveryPolicy(policy)
        capacity = max(1, min(int(max_queue_size), 64))
        if delivery is FrameDeliveryPolicy.LATEST:
            # A one-slot mailbox bounds stale-frame latency even when a process
            # queue's feeder thread has not yet made an item visible to get_nowait().
            capacity = 1
        fps_limit = max(0.0, min(float(max_fps), 120.0))
        if mode is ExecutionMode.AUTO:
            mode = ExecutionMode.PROCESS

        self.unsubscribe(module_id)
        if mode is ExecutionMode.PROCESS:
            frames = multiprocessing.get_context("spawn").Queue(maxsize=capacity)
        else:
            frames = queue.Queue(maxsize=capacity)

        subscription = _Subscription(
            module_id=module_id,
            frames=frames,
            policy=delivery,
            max_fps=fps_limit,
            camera_ids=frozenset(str(item) for item in camera_ids) if camera_ids else None,
        )
        with self._lock:
            self._subscriptions[module_id] = subscription
        return frames

    def unsubscribe(self, module_id: str) -> None:
        """Remove a subscriber and release its IPC queue if applicable."""
        with self._lock:
            subscription = self._subscriptions.pop(module_id, None)
        if subscription is None:
            return
        close = getattr(subscription.frames, "close", None)
        if callable(close):
            try:
                close()
                cancel_join = getattr(subscription.frames, "cancel_join_thread", None)
                if callable(cancel_join):
                    cancel_join()
            except (OSError, ValueError):
                pass

    def publish(
            self,
            camera_id: str,
            frame: np.ndarray,
            *,
            timestamp: float | None = None,
            frame_type: str = "source",
            metadata: dict[str, Any] | None = None,
    ) -> int:
        """Publish one frame snapshot. Queue operations never wait for consumers.

        A single snapshot copy is shared by thread subscribers. Multiprocessing queues
        serialize the packet asynchronously through their feeder threads.
        """
        if frame is None or not isinstance(frame, np.ndarray):
            return 0
        frame_timestamp = time.time() if timestamp is None else float(timestamp)
        now = time.monotonic()
        with self._lock:
            subscribers = list(self._subscriptions.values())
            if not subscribers:
                return 0
            sequence = self._sequences.get(camera_id, 0) + 1
            self._sequences[camera_id] = sequence
            eligible = []
            for subscription in subscribers:
                if subscription.camera_ids is not None and camera_id not in subscription.camera_ids:
                    continue
                if subscription.max_fps and now - subscription.last_sent < 1.0 / subscription.max_fps:
                    continue
                subscription.last_sent = now
                eligible.append(subscription)

        if not eligible:
            return 0

        try:
            snapshot = np.ascontiguousarray(frame).copy()
            snapshot.setflags(write=False)
            packet = FramePacket(
                camera_id=str(camera_id),
                sequence=sequence,
                timestamp=frame_timestamp,
                frame=snapshot,
                frame_type=frame_type,
                metadata=dict(metadata or {}),
            )
        except Exception:
            return 0

        delivered = 0
        for subscription in eligible:
            target = subscription.frames
            if subscription.policy is FrameDeliveryPolicy.LATEST:
                # Keep only the newest waiting frame; never let a slow consumer build
                # an unbounded latency backlog.
                while True:
                    try:
                        target.get_nowait()
                        subscription.dropped += 1
                    except (queue.Empty, OSError, ValueError):
                        break
            try:
                target.put_nowait(packet)
                subscription.delivered += 1
                delivered += 1
            except (queue.Full, OSError, ValueError):
                subscription.dropped += 1
        return delivered

    def stats(self) -> dict[str, dict[str, int | float | str]]:
        """Return lightweight per-subscriber delivery counters."""
        with self._lock:
            return {
                module_id: {
                    "policy": item.policy.value,
                    "max_fps": item.max_fps,
                    "delivered": item.delivered,
                    "dropped": item.dropped,
                }
                for module_id, item in self._subscriptions.items()
            }

    def close(self) -> None:
        """Release every subscriber queue."""
        with self._lock:
            module_ids = list(self._subscriptions)
        for module_id in module_ids:
            self.unsubscribe(module_id)
