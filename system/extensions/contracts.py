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
class FramePacket:
    """
    A frame snapshot delivered to an extension.

    The broker will own the copying/transport policy. Consumers must treat the
    ndarray as read-only and must not retain it indefinitely.
    """

    camera_id: str
    sequence: int
    timestamp: float
    frame: np.ndarray
    frame_type: str = "source"
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtensionEvent:
    """A small, transport-friendly event emitted by the core or an extension."""

    name: str
    timestamp: float
    payload: Mapping[str, Any] = field(default_factory=dict)
    source_extension: str | None = None
