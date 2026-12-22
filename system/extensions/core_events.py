# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Publishing helpers for the documented catalog of core extension events."""
from __future__ import annotations
from collections.abc import Mapping
from typing import Any

# Documented low-frequency events extensions may subscribe to through the
# Host API. Frame delivery never goes through EventBus.
CORE_EVENTS = (
    "counter.saved",
    "counter.reset",
    "counter.reset_current",
    "camera.started",
    "camera.stopped",
    "settings.changed",
)


def publish_core_event(context: Any, name: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """
    Publish a core event without ever letting extension failures affect core work.

    Args:
        context: Flask app context mapping or an ExtensionManager instance.
        name: Event name from the documented core catalog.
        payload: JSON-serializable event payload.

    Returns:
        The published event, or None when extensions are unavailable or publishing failed.
    """
    manager = context.get("extension_manager") if isinstance(context, Mapping) else context
    if manager is None:
        return None
    try:
        return manager.publish_event(name, dict(payload or {}))
    except Exception:
        return None
