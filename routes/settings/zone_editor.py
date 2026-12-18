# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Shared editor for camera-scoped extension zone fields."""

from flask import Response, abort, jsonify, render_template, request

from routes.settings import settings_bp
from system.auth import login_required
from system.services.counter_runtime import get_editor_snapshot_frame, require_detection_location
from system.utils.app_context import get_app_context
from system.utils.frame_utils import FrameUtils
from system.utils.i18n import trans as translate
from system.utils.logger import Logger
from system.utils.recognition_zone import ZoneValidationError, parse_normalized_zone

_SNAPSHOT_JPEG_QUALITY = 90


def _zone_context(extension_id: str, field_key: str, location: str):
    """
    Resolve a camera zone field and its configuration path.

    Args:
        extension_id: Extension identifier.
        field_key: Zone field key.
        location: Detection location identifier.

    Returns:
        Tuple of app context, config, field declaration, location, and config path.
    """
    context = get_app_context()
    config = context.get("config") if context else None
    manager = context.get("extension_manager") if context else None
    registry = getattr(manager, "settings_registry", None) if manager else None
    if config is None or registry is None:
        abort(503, translate("Configuration is unavailable"))

    extension_id = str(extension_id).strip()
    field_key = str(field_key).strip()
    location = str(location).strip()
    field = registry.camera_zone_field(extension_id, field_key)
    if field is None:
        abort(404)
    require_detection_location(location)
    path = f"detections.{location}.extensions.{extension_id}.{field_key}"
    return context, config, field, location, path


@settings_bp.route(
    "/extensions/<string:extension_id>/zone/<string:field_key>/<string:location>",
    methods=["GET"],
)
@login_required
def extension_zone_editor(extension_id: str, field_key: str, location: str):
    """
    Render the shared zone editor for one camera-scoped extension field.

    Args:
        extension_id: Extension identifier.
        field_key: Zone field key.
        location: Detection location identifier.

    Returns:
        The rendered editor page.
    """
    context, _, field, location, _ = _zone_context(extension_id, field_key, location)
    locations_dict = context.get("locations_dict", {}) if context else {}
    return render_template(
        "extensions/zone_editor.html",
        title=locations_dict.get(location, location),
        location=location,
        extension_id=extension_id,
        field=field,
    )


@settings_bp.route(
    "/extensions/<string:extension_id>/zone/<string:field_key>/<string:location>/snapshot",
    methods=["GET"],
)
@login_required
def extension_zone_snapshot(extension_id: str, field_key: str, location: str):
    """
    Return one JPEG frame for the shared zone editor.

    Args:
        extension_id: Extension identifier.
        field_key: Zone field key.
        location: Detection location identifier.

    Returns:
        A JPEG response containing one frame.
    """
    _, _, _, location, _ = _zone_context(extension_id, field_key, location)
    try:
        frame = get_editor_snapshot_frame(location)
    except Exception as exc:
        Logger().error(f"extension_zone_snapshot({location}): {exc}")
        abort(503, translate("No video frame available. Check camera or video_path."))
    if frame is None:
        abort(503, translate("No video frame available. Check camera or video_path."))
    try:
        payload = FrameUtils.encode_jpeg(frame, _SNAPSHOT_JPEG_QUALITY)
    except Exception:
        abort(500, translate("Failed to encode video frame"))

    response = Response(payload, mimetype="image/jpeg")
    response.headers["X-Frame-Width"] = str(frame.shape[1])
    response.headers["X-Frame-Height"] = str(frame.shape[0])
    return response


@settings_bp.route(
    "/extensions/<string:extension_id>/zone/<string:field_key>/<string:location>/data",
    methods=["GET"],
)
@login_required
def extension_zone_data(extension_id: str, field_key: str, location: str):
    """
    Return the normalized polygon stored for one zone field.

    Args:
        extension_id: Extension identifier.
        field_key: Zone field key.
        location: Detection location identifier.

    Returns:
        JSON containing the normalized polygon.
    """
    _, config, _, location, path = _zone_context(extension_id, field_key, location)
    try:
        zone = parse_normalized_zone(config.get(path))
    except ZoneValidationError:
        zone = []
    return jsonify({
        "location": location,
        "points": zone,
        "normalized": True,
    })


@settings_bp.route(
    "/extensions/<string:extension_id>/zone/<string:field_key>/<string:location>",
    methods=["POST"],
)
@login_required
def extension_zone_save(extension_id: str, field_key: str, location: str):
    """
    Save a normalized zone and restart the extension when its worker is running.

    Args:
        extension_id: Extension identifier.
        field_key: Zone field key.
        location: Detection location identifier.

    Returns:
        JSON save status, including whether the worker was restarted.
    """
    context, config, _, location, path = _zone_context(extension_id, field_key, location)
    if not request.is_json:
        abort(400, translate("Request must be JSON"))
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or "points" not in payload:
        abort(400, translate("Invalid recognition zone payload"))
    try:
        zone = parse_normalized_zone(payload["points"])
    except ZoneValidationError as exc:
        abort(400, str(exc))

    config.set(path, zone)
    config.save_config()

    manager = context.get("extension_manager")
    restarted = False
    restart_error = None
    if manager is not None:
        manager.configure(config.read_config())
        info = next((item for item in manager.list_extensions() if item.get("id") == extension_id), {})
        if manager.is_enabled(extension_id) and info.get("status") in {"running", "starting"}:
            try:
                manager.restart_extension(extension_id, timeout=5.0)
                restarted = True
            except Exception as exc:
                restart_error = str(exc)

    return jsonify({
        "status": "saved",
        "points": zone,
        "normalized": True,
        "restarted": restarted,
        "restart_error": restart_error,
    })
