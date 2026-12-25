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
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
import numpy as np
from system.extensions.contracts import (
    ExecutionMode,
    FrameDeliveryPolicy,
    FramePacket,
    SharedFrameRef,
)

# Internal ceiling for the effective delivery budget. Public `frames.max_fps`
# validation stays at 0-120, but the manager multiplies the per-camera value by
# the number of active cameras, so the total can legitimately exceed 120.
MAX_DELIVERY_FPS = 1000.0
_SHM_SLOTS_PER_CAMERA = 2


class _SharedSlotPool:
    """Double-buffered shared memory segments + exact per-camera acks for one subscription."""

    def __init__(self, subscriber_id: str, slots: int = _SHM_SLOTS_PER_CAMERA) -> None:
        self._subscriber_id = subscriber_id
        self._slots = max(2, int(slots))
        self._segments: dict[tuple[str, int], Any] = {}
        self._next_slot: dict[str, int] = {}
        self._ack_segments: dict[str, Any] = {}
        self._last_sent_seq: dict[str, int] = {}
        self._available: bool = True

    def _ensure_ack(self, camera_id: str) -> Any | None:
        ack_shm = self._ack_segments.get(camera_id)
        if ack_shm is not None:
            return ack_shm
        try:
            from multiprocessing.shared_memory import SharedMemory

            ack_shm = SharedMemory(create=True, size=8)
            np.ndarray((1,), dtype=np.int64, buffer=ack_shm.buf[:8])[0] = 0
            self._ack_segments[camera_id] = ack_shm
            return ack_shm
        except Exception:
            return None

    def is_camera_busy(self, camera_id: str) -> bool:
        """Return True only when the camera's last sent sequence is not yet acked."""
        sent_seq = self._last_sent_seq.get(camera_id, 0)
        if sent_seq <= 0:
            return False
        ack_shm = self._ack_segments.get(camera_id)
        if ack_shm is None:
            return False
        try:
            acked_seq = int(np.ndarray((1,), dtype=np.int64, buffer=ack_shm.buf[:8])[0])
            return acked_seq < sent_seq
        except Exception:
            return False

    def write(self, camera_id: str, frame: np.ndarray, *, sequence: int = 0) -> SharedFrameRef | None:
        """Write a contiguous frame copy into the next shared memory slot."""
        if not self._available:
            return None
        try:
            from multiprocessing.shared_memory import SharedMemory
        except Exception:
            self._available = False
            return None

        source = frame if frame.flags.c_contiguous else np.ascontiguousarray(frame)
        nbytes = int(source.nbytes)
        if nbytes <= 0:
            return None

        slot = self._next_slot.get(camera_id, 0) % self._slots
        self._next_slot[camera_id] = (slot + 1) % self._slots
        key = (camera_id, slot)
        shm = self._segments.get(key)

        if shm is None or shm.size < nbytes:
            if shm is not None:
                self._release_segment(shm)
            try:
                shm = SharedMemory(create=True, size=nbytes)
            except Exception:
                self._segments.pop(key, None)
                self._available = False
                return None
            self._segments[key] = shm

        try:
            target = np.ndarray(source.shape, dtype=source.dtype, buffer=shm.buf[:nbytes])
            np.copyto(target, source)
        except Exception:
            return None

        ack_shm = self._ensure_ack(camera_id)
        if sequence > 0 and ack_shm is not None:
            self._last_sent_seq[camera_id] = int(sequence)

        return SharedFrameRef(
            name=shm.name,
            shape=tuple(int(dim) for dim in source.shape),
            dtype=str(source.dtype),
            nbytes=nbytes,
            slot=slot,
            ack_name=ack_shm.name if ack_shm is not None else None,
            ack_index=0,
            sequence=int(sequence),
        )

    def clear_sent_seq(self, camera_id: str, sequence: int) -> None:
        if self._last_sent_seq.get(camera_id) == int(sequence):
            self._last_sent_seq[camera_id] = max(0, int(sequence) - 1)

    @staticmethod
    def _release_segment(shm: Any) -> None:
        try:
            shm.close()
        except Exception:
            pass
        try:
            shm.unlink()
        except Exception:
            pass

    def close(self) -> None:
        segments = list(self._segments.values()) + list(self._ack_segments.values())
        self._segments.clear()
        self._ack_segments.clear()
        self._last_sent_seq.clear()
        self._next_slot.clear()
        for shm in segments:
            self._release_segment(shm)


@dataclass
class _Subscription:
    extension_id: str
    frames: Any
    policy: FrameDeliveryPolicy
    max_fps: float
    camera_ids: frozenset[str] | None
    max_fps_by_camera: dict[str, float] | None = None
    last_sent: float = 0.0
    last_sent_by_camera: dict[str, float] = field(default_factory=dict)
    delivered: int = 0
    dropped: int = 0
    delivered_by_camera: dict[str, int] = field(default_factory=dict)
    dropped_by_camera: dict[str, int] = field(default_factory=dict)
    transport: str = "queue"
    shm_pool: _SharedSlotPool | None = None
    # Cameras whose frame is still sitting unread in the queue. Tracked in
    # delivery order so the oldest entry can be reconciled with the real queue
    # length once the worker consumes it.
    in_flight: deque[str] = field(default_factory=deque)

    def can_send_now(self, camera_id: str, now: float) -> bool:
        """Check per-camera FPS pacing, falling back to the global FPS limit."""
        if self.max_fps_by_camera is not None:
            cam_fps = self.max_fps_by_camera.get(camera_id)
            if cam_fps is not None:
                if cam_fps <= 0:
                    return True
                last = self.last_sent_by_camera.get(camera_id, 0.0)
                return (now - last) >= (1.0 / cam_fps)
        if self.max_fps and (now - self.last_sent) < (1.0 / self.max_fps):
            return False
        return True

    def mark_sent(self, camera_id: str, now: float) -> None:
        self.last_sent = now
        self.last_sent_by_camera[camera_id] = now

    def note_delivered(self, camera_id: str) -> None:
        self.delivered += 1
        self.delivered_by_camera[camera_id] = self.delivered_by_camera.get(camera_id, 0) + 1

    def note_dropped(self, camera_id: str) -> None:
        self.dropped += 1
        self.dropped_by_camera[camera_id] = self.dropped_by_camera.get(camera_id, 0) + 1

    def claim(self, camera_id: str) -> bool:
        """
        Reserve the single latest-frame slot of one camera.

        Uses exact per-camera shared-memory acknowledgements when available so
        out-of-order / round-robin worker consumption can never starve another
        camera. Falls back to the bounded-queue heuristic otherwise.
        """
        if self.shm_pool is not None and self.shm_pool._available:
            return not self.shm_pool.is_camera_busy(camera_id)

        load = _queue_load(self.frames)
        if load is None:
            # Platforms without a usable queue length (macOS) fall back to the
            # plain bounded-queue behavior.
            return True
        if load == 0:
            self.in_flight.clear()
        while len(self.in_flight) > load:
            self.in_flight.popleft()
        if camera_id in self.in_flight:
            return False
        self.in_flight.append(camera_id)
        return True

    def release(self, camera_id: str) -> None:
        """
        Undo a claim when the frame could not be queued after all.

        Args:
            camera_id: The camera the frame belongs to.

        Returns:
            None
        """
        if self.in_flight and self.in_flight[-1] == camera_id:
            self.in_flight.pop()
            return
        try:
            self.in_flight.remove(camera_id)
        except ValueError:
            pass


def _queue_load(target: Any) -> int | None:
    """
    Return the number of frames currently waiting in a subscriber queue.

    Args:
        target: Thread or process queue created for an extension.

    Returns:
        The queued frame count, or None when the platform cannot report it.
    """
    qsize = getattr(target, "qsize", None)
    if not callable(qsize):
        return None
    try:
        return max(0, int(qsize()))
    except (NotImplementedError, OSError, ValueError):
        return None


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
        self._has_any_subscriber: bool = False
        self._has_unrestricted_subscriber: bool = False
        self._subscribed_cameras: frozenset[str] = frozenset()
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

    def _rebuild_subscriber_index_locked(self) -> None:
        """Update lock-free publish() fast-path index while holding _lock/_condition."""
        if self._closed or not self._subscriptions:
            self._has_any_subscriber = False
            self._has_unrestricted_subscriber = False
            self._subscribed_cameras = frozenset()
            return
        unrestricted = False
        cameras: set[str] = set()
        for sub in self._subscriptions.values():
            if sub.camera_ids is None:
                unrestricted = True
            else:
                cameras.update(sub.camera_ids)
        self._has_any_subscriber = True
        self._has_unrestricted_subscriber = unrestricted
        self._subscribed_cameras = frozenset(cameras)

    def subscribe(
            self,
            extension_id: str,
            *,
            execution: ExecutionMode | str = ExecutionMode.PROCESS,
            policy: FrameDeliveryPolicy | str = FrameDeliveryPolicy.LATEST,
            max_queue_size: int = 2,
            max_fps: float = 0.0,
            camera_max_fps: Mapping[str, float] | None = None,
            camera_ids: list[str] | tuple[str, ...] | None = None,
            use_shared_memory: bool = True,
    ) -> Any:
        """
        Create a bounded queue and return its consumer endpoint.

        Args:
            extension_id: The subscriber/extension ID.
            execution: The execution mode.
            policy: The frame delivery policy.
            max_queue_size: The max queue size.
            max_fps: Fallback total delivery budget shared by all cameras.
            camera_max_fps: Optional per-camera delivery limits (FPS).
            camera_ids: The camera IDs.
            use_shared_memory: Use double-buffered shared memory for PROCESS + LATEST.

        Returns:
            The consumer endpoint.
        """
        mode = ExecutionMode(execution)
        delivery = FrameDeliveryPolicy(policy)
        # None means unrestricted; an explicit empty list means no cameras.
        camera_set = frozenset(str(item) for item in camera_ids) if camera_ids is not None else None
        capacity = max(1, min(int(max_queue_size), 64))
        if delivery is FrameDeliveryPolicy.LATEST:
            # `latest` keeps at most one pending frame per camera, so the queue
            # needs one slot per subscribed camera instead of one shared slot.
            slots = len(camera_set) if camera_set is not None else 0
            if slots:
                capacity = max(1, min(slots, 64))
        fps_limit = max(0.0, min(float(max_fps), MAX_DELIVERY_FPS))
        per_camera_fps: dict[str, float] | None = None
        if camera_max_fps is not None:
            per_camera_fps = {
                str(cam_id): max(0.0, min(float(fps), MAX_DELIVERY_FPS))
                for cam_id, fps in camera_max_fps.items()
            }
        if mode is ExecutionMode.AUTO:
            mode = ExecutionMode.PROCESS

        self.unsubscribe(extension_id)
        shm_pool: _SharedSlotPool | None = None
        if mode is ExecutionMode.PROCESS:
            frames = multiprocessing.get_context("spawn").Queue(maxsize=capacity)
            if use_shared_memory and delivery is FrameDeliveryPolicy.LATEST:
                shm_pool = _SharedSlotPool(extension_id, slots=_SHM_SLOTS_PER_CAMERA)
        else:
            frames = queue.Queue(maxsize=capacity)

        subscription = _Subscription(
            extension_id=extension_id,
            frames=frames,
            policy=delivery,
            max_fps=fps_limit,
            max_fps_by_camera=per_camera_fps,
            camera_ids=camera_set,
            transport="shm" if shm_pool is not None else "queue",
            shm_pool=shm_pool,
        )
        with self._condition:
            if self._closed:
                if shm_pool is not None:
                    shm_pool.close()
                close = getattr(frames, "close", None)
                if callable(close):
                    close()
                raise RuntimeError("FrameBroker is closed")
            self._subscriptions[extension_id] = subscription
            self._rebuild_subscriber_index_locked()
        return frames

    def unsubscribe(self, extension_id: str) -> None:
        """
        Remove a subscriber and release its IPC queue and shared memory segments.

        Args:
            extension_id: The subscriber/extension ID.

        Returns:
            None
        """
        with self._condition:
            subscription = self._subscriptions.pop(extension_id, None)
            if subscription is not None:
                self._rebuild_subscriber_index_locked()
        if subscription is None:
            return
        if subscription.shm_pool is not None:
            subscription.shm_pool.close()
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
        if not self._has_any_subscriber:
            return 0
        camera_key = str(camera_id)
        if not self._has_unrestricted_subscriber and camera_key not in self._subscribed_cameras:
            return 0
        frame_timestamp = time.time() if timestamp is None else float(timestamp)
        with self._condition:
            if self._closed or not any(
                    item.camera_ids is None or camera_key in item.camera_ids
                    for item in self._subscriptions.values()
            ):
                return 0
            self._pending_frames[camera_key] = (
                frame,
                frame_timestamp,
                frame_type,
                dict(metadata) if metadata else {},
            )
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
                try:
                    self._dispatch_single_frame(camera_id, frame, timestamp, frame_type, metadata)
                except Exception:
                    # Keep the dispatcher thread alive so a single bad frame/subscriber
                    # can never stall delivery or leak frame references.
                    continue

    def _dispatch_single_frame(
            self,
            camera_id: str,
            frame: np.ndarray,
            timestamp: float,
            frame_type: str,
            metadata: dict[str, Any],
    ) -> None:
        """Deliver one coalesced camera frame to all eligible subscribers."""
        now = time.perf_counter()
        with self._lock:
            eligible = []
            for subscription in self._subscriptions.values():
                if subscription.camera_ids is not None and camera_id not in subscription.camera_ids:
                    continue
                if not subscription.can_send_now(camera_id, now):
                    continue
                if not _queue_has_room(subscription.frames):
                    subscription.note_dropped(camera_id)
                    continue
                if not subscription.claim(camera_id):
                    # This camera already has an unread latest frame in
                    # the queue; keep the queued one and drop the newer.
                    subscription.note_dropped(camera_id)
                    continue
                subscription.mark_sent(camera_id, now)
                eligible.append(subscription)
            if eligible:
                sequence = self._sequences.get(camera_id, 0) + 1
                self._sequences[camera_id] = sequence

        if not eligible:
            return

        needs_queue_snapshot = any(sub.shm_pool is None for sub in eligible)
        queue_packet: FramePacket | None = None
        if needs_queue_snapshot:
            try:
                source = frame if frame.flags.c_contiguous else np.ascontiguousarray(frame)
                snapshot = source.copy()
                snapshot.setflags(write=False)
                queue_packet = FramePacket(
                    camera_id=camera_id,
                    sequence=sequence,
                    timestamp=timestamp,
                    frame=snapshot,
                    frame_type=frame_type,
                    metadata=metadata,
                )
            except Exception:
                with self._lock:
                    for subscription in eligible:
                        if subscription.shm_pool is None:
                            subscription.release(camera_id)

        for subscription in eligible:
            packet: FramePacket | None = None
            if subscription.shm_pool is not None:
                ref = subscription.shm_pool.write(camera_id, frame, sequence=sequence)
                if ref is not None:
                    subscription.transport = "shm"
                    packet = FramePacket(
                        camera_id=camera_id,
                        sequence=sequence,
                        timestamp=timestamp,
                        frame=ref,
                        frame_type=frame_type,
                        metadata=metadata,
                    )
                else:
                    # Shared memory unavailable: fall back to queue copy.
                    subscription.transport = "queue"
                    if queue_packet is None:
                        try:
                            source = frame if frame.flags.c_contiguous else np.ascontiguousarray(frame)
                            snapshot = source.copy()
                            snapshot.setflags(write=False)
                            queue_packet = FramePacket(
                                camera_id=camera_id,
                                sequence=sequence,
                                timestamp=timestamp,
                                frame=snapshot,
                                frame_type=frame_type,
                                metadata=metadata,
                            )
                        except Exception:
                            with self._lock:
                                subscription.release(camera_id)
                            continue
                    packet = queue_packet
            else:
                packet = queue_packet

            if packet is None:
                continue

            try:
                subscription.frames.put_nowait(packet)
                with self._lock:
                    subscription.note_delivered(camera_id)
            except (queue.Full, OSError, ValueError):
                with self._lock:
                    if subscription.shm_pool is not None:
                        subscription.shm_pool.clear_sent_seq(camera_id, sequence)
                    subscription.release(camera_id)
                    subscription.note_dropped(camera_id)

    def stats(self) -> dict[str, dict[str, Any]]:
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
                    "max_fps_by_camera": dict(item.max_fps_by_camera) if item.max_fps_by_camera is not None else None,
                    "transport": item.transport,
                    "delivered": item.delivered,
                    "dropped": item.dropped,
                    "delivered_by_camera": dict(item.delivered_by_camera),
                    "dropped_by_camera": dict(item.dropped_by_camera),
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
            self._has_any_subscriber = False
            self._has_unrestricted_subscriber = False
            self._subscribed_cameras = frozenset()
            self._pending_frames.clear()
            self._condition.notify_all()
        if self._dispatcher.is_alive() and threading.current_thread() is not self._dispatcher:
            self._dispatcher.join(timeout=2.0)
        with self._lock:
            extension_ids = list(self._subscriptions)
        for extension_id in extension_ids:
            self.unsubscribe(extension_id)
