# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Stable contracts shared by the CVCounter core and its extensions."""

from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import numpy as np


class ExecutionMode(str, Enum):
    """Where an extension is expected to execute."""

    AUTO = "auto"
    THREAD = "thread"
    PROCESS = "process"


class FrameDeliveryPolicy(str, Enum):
    """Frame backlog policy. Runtime delivery is implemented by the video broker."""

    LATEST = "latest"
    ALL = "all"


class ExtensionStatus(str, Enum):
    """Lifecycle states exposed by the extension manager."""

    DISCOVERED = "discovered"
    DISABLED = "disabled"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


@dataclass(frozen=True)
class ExtensionContext:
    """
    Serializable, extension-scoped startup context.

    Do not put Flask objects, database sessions, camera capture handles, or other
    process-local runtime objects here. Keep this payload safe to pass over IPC.
    """

    extension_id: str
    config: Mapping[str, Any] = field(default_factory=dict)
    data_dir: str | None = None
    app_version: str | None = None
    frames: Any = None
    camera_settings: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    # Populated by the runner with a HostClient. Never serialize this field
    # into the startup payload: the worker receives its own client instance.
    host: Any = None


@dataclass(frozen=True)
class SharedFrameRef:
    """
    Lightweight descriptor pointing to a frame stored in shared memory.

    Used by ``FrameBroker`` in ``PROCESS`` execution mode to avoid pickling
    multi-megabyte image arrays through ``multiprocessing.Queue`` pipes.
    """

    name: str
    shape: tuple[int, ...]
    dtype: str
    nbytes: int
    slot: int = 0
    ack_name: str | None = None
    ack_index: int = 0
    sequence: int = 0


@dataclass(frozen=True)
class FramePacket:
    """
    A frame snapshot delivered to an extension.

    The broker owns the copying/transport policy. Consumers must treat the
    ndarray as read-only and must not retain it indefinitely.
    """

    camera_id: str
    sequence: int
    timestamp: float
    frame: np.ndarray | SharedFrameRef | None
    frame_type: str = "source"
    metadata: Mapping[str, Any] = field(default_factory=dict)


def _write_shared_ack(ref: SharedFrameRef, sequence: int) -> None:
    """Best-effort atomic int64 acknowledgement written by the worker."""
    if not ref.ack_name or sequence <= 0:
        return
    shm = None
    try:
        from multiprocessing.shared_memory import SharedMemory

        shm = SharedMemory(name=ref.ack_name, create=False)
        offset = max(0, int(ref.ack_index)) * 8
        if offset + 8 <= shm.size:
            view = np.ndarray((1,), dtype=np.int64, buffer=shm.buf[offset:offset + 8])
            if sequence > int(view[0]):
                view[0] = int(sequence)
    except Exception:
        pass
    finally:
        if shm is not None:
            try:
                shm.close()
            except Exception:
                pass


def ack_frame_packet(packet: FramePacket | None) -> None:
    """Acknowledge a ``FramePacket`` when skipped/superseded without attaching."""
    if packet is None:
        return
    raw = packet.frame
    if isinstance(raw, SharedFrameRef):
        _write_shared_ack(raw, int(raw.sequence or packet.sequence))


class AttachedSharedFrame:
    """Context manager attaching a ``SharedFrameRef`` as a read-only ndarray."""

    def __init__(self, ref: SharedFrameRef, sequence: int = 0) -> None:
        self._ref = ref
        self._sequence = int(sequence or ref.sequence)
        self._shm: Any = None
        self.array: np.ndarray | None = None

    def __enter__(self) -> np.ndarray:
        from multiprocessing.shared_memory import SharedMemory

        self._shm = SharedMemory(name=self._ref.name, create=False)
        view = np.ndarray(
            self._ref.shape,
            dtype=np.dtype(self._ref.dtype),
            buffer=self._shm.buf[:self._ref.nbytes],
        )
        view.setflags(write=False)
        self.array = view
        return view

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.array = None
        if self._shm is not None:
            try:
                self._shm.close()
            except Exception:
                pass
            self._shm = None
        _write_shared_ack(self._ref, self._sequence)


def attach_frame_packet(packet: FramePacket) -> tuple[np.ndarray | None, Any]:
    """
    Return ``(frame_array, closer)`` for a ``FramePacket``.

    When the packet carries a ``SharedFrameRef``, the caller must invoke the
    returned ``closer()`` (or use ``AttachedSharedFrame``) once done with the
    frame so the worker releases its shared memory handle promptly and
    acknowledges the camera slot back to ``FrameBroker``.
    """
    raw = packet.frame
    if isinstance(raw, SharedFrameRef):
        ctx = AttachedSharedFrame(raw, sequence=int(packet.sequence))
        frame = ctx.__enter__()
        return frame, lambda: ctx.__exit__(None, None, None)
    return raw, lambda: None


@dataclass(frozen=True)
class ExtensionEvent:
    """A small, transport-friendly event emitted by the core or an extension."""

    name: str
    timestamp: float
    payload: Mapping[str, Any] = field(default_factory=dict)
    source_extension: str | None = None
