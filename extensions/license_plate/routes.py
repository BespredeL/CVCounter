# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""HTTP routes owned by the license_plate extension."""
from __future__ import annotations
from flask import Blueprint, Response, abort, jsonify, render_template, request
from system.auth import login_required
from system.services.counter_runtime import get_editor_snapshot_frame, require_detection_location
from system.utils.app_context import get_app_context
from system.utils.frame_utils import FrameUtils
from system.utils.i18n import trans as translate
from system.utils.logger import Logger
from system.utils.recognition_zone import ZoneValidationError, parse_normalized_zone

bp = Blueprint("license_plate", __name__)
_ZONE_SNAPSHOT_JPEG_QUALITY = 90


def _allow_when_disabled(view):
    """Allow zone configuration even while the extension itself is disabled."""
    view._cv_allow_when_extension_disabled = True
    return view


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

    return jsonify({
        "id": "license_plate",
        "enabled": manager.is_enabled("license_plate"),
        "status": info.get("status", "unknown"),
        "frame_stats": manager.frame_stats().get("license_plate"),
        "cameras": enabled_cameras,
    })


@bp.route("/zone/<string:location>", methods=["GET"])
@login_required
@_allow_when_disabled
def zone_editor(location: str):
    """
    Render the visual recognition-zone editor for one counter.

    Args:
        location: Detection location identifier.

    Returns:
        The rendered editor page.
    """
    context = get_app_context()
    location = str(location).strip()
    require_detection_location(location)
    locations_dict = context.get("locations_dict", {}) if context else {}
    return render_template(
        "extension_ui/license_plate/zone_editor.html",
        title=locations_dict.get(location, location),
        location=location,
    )


@bp.route("/zone/<string:location>/snapshot", methods=["GET"])
@login_required
@_allow_when_disabled
def zone_snapshot(location: str):
    """
    Return a single raw JPEG frame for the recognition-zone editor background.

    Args:
        location: Detection location identifier.

    Returns:
        A JPEG response containing one frame.
    """
    location = str(location).strip()
    require_detection_location(location)

    try:
        frame = get_editor_snapshot_frame(location)
    except Exception as exc:
        Logger().error(f"zone_snapshot({location}): {exc}")
        abort(503, translate("No video frame available. Check camera or video_path."))

    if frame is None:
        abort(503, translate("No video frame available. Check camera or video_path."))

    try:
        payload = FrameUtils.encode_jpeg(frame, _ZONE_SNAPSHOT_JPEG_QUALITY)
    except Exception:
        abort(500, translate("Failed to encode video frame"))

    response = Response(payload, mimetype="image/jpeg")
    response.headers["X-Frame-Width"] = str(frame.shape[1])
    response.headers["X-Frame-Height"] = str(frame.shape[0])
    return response


@bp.route("/zone/<string:location>/data", methods=["GET"])
@login_required
@_allow_when_disabled
def zone_data(location: str):
    """
    Return the normalized recognition zone configured for one counter.

    Args:
        location: Detection location identifier.

    Returns:
        JSON containing the normalized recognition-zone polygon.
    """
    context = get_app_context()
    config = context.get("config") if context else None
    if config is None:
        abort(503, translate("Configuration is unavailable"))
    location = str(location).strip()
    require_detection_location(location)

    raw_zone = config.get(f"detections.{location}.extensions.license_plate.recognition_zone")
    try:
        zone = parse_normalized_zone(raw_zone)
    except ZoneValidationError:
        zone = []

    return jsonify({
        "location": location,
        "recognition_zone": zone,
        "normalized": True,
    })


@bp.route("/zone/<string:location>", methods=["POST"])
@login_required
@_allow_when_disabled
def zone_save(location: str):
    """
    Save the normalized recognition-zone polygon for one counter.

    Args:
        location: Detection location identifier.

    Returns:
        JSON save status including whether the running extension was restarted.
    """
    context = get_app_context()
    config = context.get("config") if context else None
    if config is None:
        abort(503, translate("Configuration is unavailable"))
    location = str(location).strip()
    require_detection_location(location)

    if not request.is_json:
        abort(400, translate("Request must be JSON"))
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        abort(400, translate("Invalid recognition zone payload"))
    if "recognition_zone" not in payload and "points" not in payload:
        abort(400, translate("Invalid recognition zone payload"))
    raw_zone = payload["recognition_zone"] if "recognition_zone" in payload else payload["points"]
    try:
        zone = parse_normalized_zone(raw_zone)
    except ZoneValidationError as exc:
        abort(400, str(exc))

    config.set(f"detections.{location}.extensions.license_plate.recognition_zone", zone)
    config.save_config()

    manager = context.get("extension_manager")
    restarted = False
    restart_error = None
    if manager is not None:
        manager.configure(config.read_config())
        info = next((item for item in manager.list_extensions() if item.get("id") == "license_plate"), {})
        if manager.is_enabled("license_plate") and info.get("status") in {"running", "starting"}:
            try:
                manager.restart_extension("license_plate", timeout=5.0)
                restarted = True
            except Exception as exc:
                restart_error = str(exc)

    return jsonify({
        "status": "saved",
        "recognition_zone": zone,
        "normalized": True,
        "restarted": restarted,
        "restart_error": restart_error,
    })
