# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Host-owned runtime settings schema for CVCounter extensions."""
from __future__ import annotations
from collections.abc import Iterable, Mapping
from typing import Any

FRAME_CAPABILITIES = frozenset({
    "frame_consumer",
    "video_processor",
    "detection",
    "recognition",
})

_FRAME_FIELD_TYPES = {
    "workers_mode": "select",
    "workers": "integer",
    "queue_size": "integer",
    "max_fps": "number",
}


def frame_field_type(key: str) -> str | None:
    """
    Return the coerced type for built-in ``extensions.<id>.frames.<key>`` fields.

    Args:
        key: Frame setting key.

    Returns:
        Field type, or None when the key is not a built-in frame setting.
    """
    return _FRAME_FIELD_TYPES.get(str(key))


def build_extension_runtime_fields(
        extension_id: str,
        *,
        capabilities: Iterable[str],
        manifest_workers: str | int,
        extension_config: Mapping[str, Any] | None = None,
        tab_id: str = "general",
) -> list[dict[str, Any]]:
    """
    Build host-owned runtime fields for an extension card.

    Args:
        extension_id: Extension identifier.
        capabilities: Extension capabilities from the manifest.
        manifest_workers: Default worker policy from the manifest.
        extension_config: Persisted extension runtime configuration.
        tab_id: Legacy tab id used by the flat tab projection.

    Returns:
        Runtime field descriptors shown before extension-declared fields.
    """
    config = extension_config if isinstance(extension_config, Mapping) else {}
    enabled_field = {
        "key": "enabled",
        "label": "Enable extension",
        "type": "checkbox",
        "scope": "extension",
        "tab": tab_id,
        "group": "",
        "help": "Turns the extension on and starts its worker immediately. Turning it off stops the worker without restarting the application.",
        "default": False,
        "required": False,
        "options": [],
        "extension_id": extension_id,
        "name": f"extensions-{extension_id}-enabled",
        "value": bool(config.get("enabled", False)),
    }
    runtime_fields: list[dict[str, Any]] = [enabled_field]
    if not FRAME_CAPABILITIES.intersection(capabilities or ()):
        return runtime_fields

    frame_cfg = config.get("frames", {})
    if not isinstance(frame_cfg, Mapping):
        frame_cfg = {}

    if isinstance(manifest_workers, int):
        default_mode = "fixed"
        default_workers = manifest_workers
    elif manifest_workers == "per_camera":
        default_mode = "per_camera"
        default_workers = 1
    else:
        default_mode = "single"
        default_workers = 1

    raw_mode = frame_cfg.get("workers_mode")
    if raw_mode not in {"single", "per_camera", "fixed"}:
        if isinstance(frame_cfg.get("workers"), int) and frame_cfg.get("workers") > 1:
            raw_mode = "fixed"
        else:
            raw_mode = default_mode

    runtime_fields.extend([
        {
            "key": "frames_workers_mode",
            "label": "Worker scaling mode",
            "type": "select",
            "scope": "extension",
            "tab": tab_id,
            "group": "Performance",
            "help": "single = one shared worker; per_camera = one worker per enabled camera; fixed = custom worker count.",
            "default": default_mode,
            "required": False,
            "options": ["single", "per_camera", "fixed"],
            "extension_id": extension_id,
            "name": f"extensions-{extension_id}-frames-workers_mode",
            "value": raw_mode,
        },
        {
            "key": "frames_workers",
            "label": "Worker count (fixed mode)",
            "type": "integer",
            "scope": "extension",
            "tab": tab_id,
            "group": "",
            "help": "Number of workers when scaling mode is set to 'fixed' (capped at the number of enabled cameras).",
            "default": default_workers,
            "required": False,
            "options": [],
            "min": 1,
            "max": 16,
            "step": 1,
            "extension_id": extension_id,
            "name": f"extensions-{extension_id}-frames-workers",
            "value": frame_cfg.get("workers", default_workers),
        },
        {
            "key": "frames_queue_size",
            "label": "Frame queue size",
            "type": "integer",
            "scope": "extension",
            "tab": tab_id,
            "group": "",
            "help": "Maximum buffered frame descriptors per worker queue.",
            "default": 2,
            "required": False,
            "options": [],
            "min": 1,
            "max": 64,
            "step": 1,
            "extension_id": extension_id,
            "name": f"extensions-{extension_id}-frames-queue_size",
            "value": frame_cfg.get("queue_size", 2),
        },
        {
            "key": "frames_max_fps",
            "label": "Total FPS limit (0 = auto)",
            "type": "number",
            "scope": "extension",
            "tab": tab_id,
            "group": "",
            "help": "Global FPS ceiling across all cameras for this extension. 0 uses each camera's process_fps automatically.",
            "default": 0,
            "required": False,
            "options": [],
            "min": 0,
            "max": 120,
            "step": 1,
            "extension_id": extension_id,
            "name": f"extensions-{extension_id}-frames-max_fps",
            "value": frame_cfg.get("max_fps", 0),
        },
    ])
    return runtime_fields


def build_camera_enabled_field(
        extension_id: str,
        camera_id: str,
        *,
        value: bool,
) -> dict[str, Any]:
    """
    Build the host-owned per-camera enable toggle for an extension card.

    Args:
        extension_id: Extension identifier.
        camera_id: Camera identifier.
        value: Current enabled state.

    Returns:
        Runtime field descriptor for the per-camera toggle.
    """
    return {
        "key": "enabled",
        "label": "Enable extension for this camera",
        "type": "checkbox",
        "scope": "camera",
        "group": "",
        "help": "",
        "options": [],
        "extension_id": extension_id,
        "name": f"detections-{camera_id}-extensions-{extension_id}-enabled",
        "value": bool(value),
    }
