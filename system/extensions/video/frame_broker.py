# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Bounded, asynchronous fan-out of frames from existing camera counters."""
from __future__ import annotations
import multiprocessing
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any
import numpy as np
from system.extensions.contracts import ExecutionMode, FrameDeliveryPolicy, FramePacket


@dataclass
class _Subscription:
    extension_id: str
    frames: Any
    policy: FrameDeliveryPolicy
    max_fps: float
    camera_ids: frozenset[str] | None
    last_sent: float = 0.0
    delivered: int = 0
    dropped: int = 0


def _queue_has_room(target: Any) -> bool:
    """
    Return whether a subscriber queue can take another frame without removing one.

    Args:
        target: Thread or process queue created for an extension.

    Returns:
        False when the queue reports that it is full.
    """
    full = getattr(target, "full", None)
    if not callable(full):
        return True
    try:
        return not full()
    except (NotImplementedError, OSError, ValueError):
        return True


class FrameBroker:
    """
    Fan out frame snapshots asynchronously through bounded extension queues.

    publish() only replaces a per-camera latest-frame reference and signals the
    dispatcher. Snapshot copying and queue delivery happen on the broker thread, so
    the camera/counting loop never performs image copies or IPC queue operations.
    Source frames are treated as immutable after publication; current video sources
    return stable frame objects which are replaced, rather than modified in place.
    """

    def __init__(self) -> None:
        """
        Initialize the frame broker.

        Returns:
            None
        """
        self._subscriptions: dict[str, _Subscription] = {}
        self._sequences: dict[str, int] = {}
        self._pending_frames: dict[str, tuple[np.ndarray, float, str, dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._closed = False
        self._dispatcher = threading.Thread(
            target=self._dispatch_loop,
            name="extension-frame-broker",
            daemon=True,
        )
        self._dispatcher.start()

    def subscribe(
            self,
            extension_id: str,
            *,
            execution: ExecutionMode | str = ExecutionMode.PROCESS,
            policy: FrameDeliveryPolicy | str = FrameDeliveryPolicy.LATEST,
            max_queue_size: int = 2,
            max_fps: float = 0.0,
            camera_ids: list[str] | tuple[str, ...] | None = None,
    ) -> Any:
        """
        Create a bounded queue and return its consumer endpoint.

        Args:
            extension_id: The extension ID.
            execution: The execution mode.
            policy: The frame delivery policy.
            max_queue_size: The max queue size.
            max_fps: The max FPS.
            camera_ids: The camera IDs.

        Returns:
            The consumer endpoint.
        """
        mode = ExecutionMode(execution)
        delivery = FrameDeliveryPolicy(policy)
        capacity = max(1, min(int(max_queue_size), 64))
        if delivery is FrameDeliveryPolicy.LATEST:
            capacity = 1
        fps_limit = max(0.0, min(float(max_fps), 120.0))
        if mode is ExecutionMode.AUTO:
            mode = ExecutionMode.PROCESS

        self.unsubscribe(extension_id)
        if mode is ExecutionMode.PROCESS:
            frames = multiprocessing.get_context("spawn").Queue(maxsize=capacity)
        else:
            frames = queue.Queue(maxsize=capacity)

        subscription = _Subscription(
            extension_id=extension_id,
            frames=frames,
            policy=delivery,
            max_fps=fps_limit,
            # None means unrestricted; an explicit empty list means no cameras.
            camera_ids=frozenset(str(item) for item in camera_ids) if camera_ids is not None else None,
        )
        with self._condition:
            if self._closed:
                close = getattr(frames, "close", None)
                if callable(close):
                    close()
                raise RuntimeError("FrameBroker is closed")
            self._subscriptions[extension_id] = subscription
        return frames

    def unsubscribe(self, extension_id: str) -> None:
        """
        Remove a subscriber and release its IPC queue if applicable.

        Args:
            extension_id: The extension ID.

        Returns:
            None
        """
        with self._condition:
            subscription = self._subscriptions.pop(extension_id, None)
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
        """
        Queue the latest frame reference without copying or touching IPC queues.

        Args:
            camera_id: The camera ID.
            frame: The frame.
            timestamp: The timestamp.
            frame_type: The frame type.
            metadata: The metadata.

        Returns:
            1 when a frame is accepted for asynchronous dispatch, otherwise 0.
        """
        if frame is None or not isinstance(frame, np.ndarray):
            return 0
        camera_key = str(camera_id)
        frame_timestamp = time.time() if timestamp is None else float(timestamp)
        with self._condition:
            if self._closed or not any(
                    item.camera_ids is None or camera_key in item.camera_ids
                    for item in self._subscriptions.values()
            ):
                return 0
            self._pending_frames[camera_key] = (frame, frame_timestamp, frame_type, dict(metadata or {}))
            self._condition.notify()
        return 1

    def _dispatch_loop(self) -> None:
        """
        Copy and fan out coalesced frames outside the camera thread.

        Returns:
            None
        """
        while True:
            with self._condition:
                while not self._pending_frames and not self._closed:
                    self._condition.wait()
                if self._closed:
                    return
                pending = self._pending_frames
                self._pending_frames = {}

            for camera_id, (frame, timestamp, frame_type, metadata) in pending.items():
                now = time.monotonic()
                with self._lock:
                    eligible = []
                    for subscription in self._subscriptions.values():
                        if subscription.camera_ids is not None and camera_id not in subscription.camera_ids:
                            continue
                        if subscription.max_fps and now - subscription.last_sent < 1.0 / subscription.max_fps:
                            continue
                        if not _queue_has_room(subscription.frames):
                            subscription.dropped += 1
                            continue
                        subscription.last_sent = now
                        eligible.append(subscription)
                    if eligible:
                        sequence = self._sequences.get(camera_id, 0) + 1
                        self._sequences[camera_id] = sequence

                if not eligible:
                    continue

                try:
                    snapshot = np.ascontiguousarray(frame).copy()
                    snapshot.setflags(write=False)
                except Exception:
                    continue

                packet = FramePacket(
                    camera_id=camera_id,
                    sequence=sequence,
                    timestamp=timestamp,
                    frame=snapshot,
                    frame_type=frame_type,
                    metadata=metadata,
                )
                for subscription in eligible:
                    # A latest-frame queue already holds one unread snapshot. Taking it
                    # back here would unpickle that frame inside the web process and
                    # stall video and the interface. Leave it for the worker and drop
                    # the newer copy until the queue has room.
                    try:
                        subscription.frames.put_nowait(packet)
                        subscription.delivered += 1
                    except (queue.Full, OSError, ValueError):
                        subscription.dropped += 1

    def stats(self) -> dict[str, dict[str, int | float | str]]:
        """
        Return lightweight per-subscriber delivery counters.

        Returns:
            The stats.
        """
        with self._lock:
            return {
                extension_id: {
                    "policy": item.policy.value,
                    "max_fps": item.max_fps,
                    "delivered": item.delivered,
                    "dropped": item.dropped,
                }
                for extension_id, item in self._subscriptions.items()
            }

    def close(self) -> None:
        """
        Stop the dispatcher and release every subscriber queue.

        Returns:
            None
        """
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._pending_frames.clear()
            self._condition.notify_all()
        if self._dispatcher.is_alive() and threading.current_thread() is not self._dispatcher:
            self._dispatcher.join(timeout=2.0)
        with self._lock:
            extension_ids = list(self._subscriptions)
        for extension_id in extension_ids:
            self.unsubscribe(extension_id)
