# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""CVCounter extension system public interfaces."""
from system.extensions.contracts import (
    ExecutionMode,
    FrameDeliveryPolicy,
    FramePacket,
    ExtensionContext,
    ExtensionEvent,
    ExtensionStatus,
)
from system.extensions.manager import ExtensionManager
from system.extensions.manifest import ExtensionManifest
from system.extensions.registry import ExtensionDescriptor, ExtensionRegistry
from system.extensions.runtime.supervisor import ExtensionSupervisor
from system.extensions.video.frame_broker import FrameBroker

__all__ = [
    "ExecutionMode",
    "FrameBroker",
    "FrameDeliveryPolicy",
    "FramePacket",
    "ExtensionContext",
    "ExtensionDescriptor",
    "ExtensionEvent",
    "ExtensionManager",
    "ExtensionManifest",
    "ExtensionRegistry",
    "ExtensionStatus",
    "ExtensionSupervisor",
]
