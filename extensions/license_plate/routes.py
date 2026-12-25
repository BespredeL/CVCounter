# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""HTTP routes owned by the license_plate extension."""
from __future__ import annotations

from flask import Blueprint, jsonify
from system.auth import login_required
from system.utils.app_context import get_app_context
from system.utils.redact import mask_url

bp = Blueprint("license_plate", __name__)


@bp.route("/status", methods=["GET"])
@login_required
def status():
    """
    Return runtime status, frame broker metrics, and enabled cameras for license_plate.

    Returns:
        A JSON response containing the status, frame broker metrics, and enabled cameras.
    """
    context = get_app_context()
    manager = context.get("extension_manager") if context else None
    config = context.get("config").read_config() if context and context.get("config") else {}
    if manager is None:
        return jsonify({
            "id": "license_plate",
            "enabled": False,
            "status": "unavailable"
        }), 503

    info = next((item for item in manager.list_extensions() if item["id"] == "license_plate"), {})
    _, camera_settings = manager.settings_registry.runtime_settings("license_plate", config)
    enabled_cameras = sorted(
        camera_id
        for camera_id, cam_cfg in camera_settings.items()
        if cam_cfg.get("enabled", False)
    )
    fallback_cameras = {
        camera_id: mask_url(str(camera_settings[camera_id].get("fallback_camera") or "").strip())
        for camera_id in enabled_cameras
        if str(camera_settings[camera_id].get("fallback_camera") or "").strip()
    }

    return jsonify({
        "id": "license_plate",
        "enabled": manager.is_enabled("license_plate"),
        "status": info.get("status", "unknown"),
        "frame_stats": manager.frame_stats().get("license_plate"),
        "cameras": enabled_cameras,
        "fallback_cameras": fallback_cameras,
    })
