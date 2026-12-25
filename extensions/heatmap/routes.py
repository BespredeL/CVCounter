# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""HTTP routes owned by the heatmap extension."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file
from sqlalchemy import func

from extensions.heatmap.engine import (
    SUPPORTED_COLORMAPS,
    clear_live_files,
    live_paths,
    load_live_bg,
    load_live_grid,
    load_live_meta,
    normalize_colormap,
    render_heatmap_png,
    snapshots_dir,
)
from extensions.heatmap.handlers import get_data_dir, save_snapshot_to_db
from extensions.heatmap.models import HeatmapSnapshot
from system.auth import login_required
from system.utils.app_context import get_app_context

bp = Blueprint("heatmap", __name__)


def _get_manager_and_cfg():
    """
    Retrieve app context, extension manager, config dict, and database manager.

    Returns:
        Tuple of ``(context, manager, config, db_manager)``.
    """
    context = get_app_context() or {}
    manager = context.get("extension_manager")
    config = context.get("config").read_config() if context.get("config") else {}
    db_manager = context.get("db_manager")
    return context, manager, config, db_manager


def _enabled_cameras(manager, config) -> list[str]:
    """
    Return sorted camera IDs where the heatmap extension is enabled.

    Args:
        manager: Extension manager instance.
        config: Application configuration mapping.

    Returns:
        Sorted list of enabled camera IDs.
    """
    if manager is None:
        return []
    try:
        _, camera_settings = manager.settings_registry.runtime_settings("heatmap", config)
        return sorted(
            cam_id for cam_id, cam_cfg in camera_settings.items() if cam_cfg.get("enabled", False)
        )
    except Exception:
        return []


def _effective_camera_cfg(manager, config, camera_id: str) -> dict:
    """
    Merge global heatmap settings with per-camera overrides.

    Args:
        manager: Extension manager instance.
        config: Application configuration mapping.
        camera_id: Camera identifier.

    Returns:
        Merged settings dictionary for the camera.
    """
    if manager is None:
        return {}
    try:
        g_cfg, c_cfg = manager.settings_registry.runtime_settings("heatmap", config)
        merged = dict(g_cfg or {})
        cam_override = (c_cfg or {}).get(camera_id, {})
        if isinstance(cam_override, dict):
            for k, v in cam_override.items():
                if v is not None and v != "":
                    merged[k] = v
        return merged
    except Exception:
        return {}


def _all_known_locations(manager, config, db_manager) -> list[str]:
    """
    Collect all known camera locations from settings, config, and snapshots DB.

    Args:
        manager: Extension manager instance.
        config: Application configuration mapping.
        db_manager: Database manager instance.

    Returns:
        Sorted list of unique camera location identifiers.
    """
    locations = set(_enabled_cameras(manager, config))
    if isinstance(config, dict):
        for loc in (config.get("cameras") or {}).keys():
            if loc:
                locations.add(str(loc))
    if db_manager is not None:
        try:
            with db_manager.session_scope() as session:
                for (cam_id,) in session.query(func.distinct(HeatmapSnapshot.camera_id)).all():
                    if cam_id:
                        locations.add(str(cam_id))
        except Exception:
            pass
    return sorted(locations)


@bp.route("/", methods=["GET"])
@login_required
def viewer():
    """Render the interactive Heatmaps viewer and snapshot history page."""
    _, manager, config, db_manager = _get_manager_and_cfg()
    enabled = _enabled_cameras(manager, config)
    locations = _all_known_locations(manager, config, db_manager)
    selected_camera = str(request.args.get("camera_id") or "").strip()
    if not selected_camera:
        selected_camera = enabled[0] if enabled else (locations[0] if locations else "")

    cam_cfg = _effective_camera_cfg(manager, config, selected_camera) if selected_camera else {}
    default_colormap = normalize_colormap(cam_cfg.get("colormap", "inferno"))
    default_alpha = float(cam_cfg.get("overlay_alpha", 0.65))
    default_blur = float(cam_cfg.get("blur_sigma", 3.0))

    snapshots = []
    if db_manager is not None:
        try:
            with db_manager.session_scope() as session:
                q = session.query(HeatmapSnapshot)
                if selected_camera and request.args.get("all_snapshots") != "1":
                    q = q.filter(HeatmapSnapshot.camera_id == selected_camera)
                rows = q.order_by(HeatmapSnapshot.id.desc()).limit(60).all()
                snapshots = [
                    {
                        "id": r.id,
                        "camera_id": r.camera_id,
                        "counter_id": r.counter_id,
                        "trigger": r.trigger,
                        "colormap": r.colormap,
                        "frames_processed": r.frames_processed,
                        "active_frames": r.active_frames,
                        "motion_ratio": r.motion_ratio,
                        "peak_value": r.peak_value,
                        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
                        "image_url": f"/extensions/heatmap/snapshots/{r.id}/image.png",
                    }
                    for r in rows
                ]
        except Exception:
            snapshots = []

    meta = load_live_meta(get_data_dir(manager), selected_camera) if selected_camera else {}

    return render_template(
        "extension_ui/heatmap/pages/viewer.html",
        selected_camera=selected_camera,
        enabled_cameras=enabled,
        locations=locations,
        colormaps=SUPPORTED_COLORMAPS,
        default_colormap=default_colormap,
        default_alpha=default_alpha,
        default_blur=default_blur,
        meta=meta,
        snapshots=snapshots,
    )


@bp.route("/status", methods=["GET"])
@login_required
def status():
    """Return runtime status, enabled cameras and snapshot counts."""
    _, manager, config, db_manager = _get_manager_and_cfg()
    if manager is None:
        return jsonify({"id": "heatmap", "enabled": False, "status": "unavailable"}), 503

    info = next((item for item in manager.list_extensions() if item["id"] == "heatmap"), {})
    enabled = _enabled_cameras(manager, config)
    total_snapshots = 0
    if db_manager is not None:
        try:
            with db_manager.session_scope() as session:
                total_snapshots = int(session.query(func.count(HeatmapSnapshot.id)).scalar() or 0)
        except Exception:
            pass

    return jsonify({
        "id": "heatmap",
        "enabled": manager.is_enabled("heatmap"),
        "status": info.get("status", "unknown"),
        "frame_stats": manager.frame_stats().get("heatmap"),
        "cameras": enabled,
        "total_snapshots": total_snapshots,
    })


@bp.route("/meta/<path:camera_id>", methods=["GET"])
@login_required
def camera_meta(camera_id: str):
    """
    Return current live heatmap metadata for a camera.

    Args:
        camera_id: Camera identifier.

    Returns:
        Flask JSON response with live metadata.
    """
    _, manager, config, _ = _get_manager_and_cfg()
    data_dir = get_data_dir(manager)
    meta = load_live_meta(data_dir, camera_id)
    bg_exists = live_paths(data_dir, camera_id)["bg"].is_file()
    grid_exists = live_paths(data_dir, camera_id)["grid"].is_file()
    meta["has_background"] = bg_exists
    meta["has_data"] = grid_exists
    meta["camera_enabled"] = camera_id in _enabled_cameras(manager, config)
    return jsonify(meta)


@bp.route("/image/<path:camera_id>.png", methods=["GET"])
@login_required
def live_image(camera_id: str):
    """
    Render and serve the live heatmap PNG for a camera.

    Args:
        camera_id: Camera identifier.

    Returns:
        Flask PNG image response.
    """
    _, manager, config, _ = _get_manager_and_cfg()
    data_dir = get_data_dir(manager)
    cam_cfg = _effective_camera_cfg(manager, config, camera_id)

    colormap = normalize_colormap(request.args.get("colormap") or cam_cfg.get("colormap", "inferno"))
    try:
        alpha = float(request.args.get("alpha", cam_cfg.get("overlay_alpha", 0.65)))
    except (TypeError, ValueError):
        alpha = 0.65
    try:
        blur = float(request.args.get("blur", cam_cfg.get("blur_sigma", 3.0)))
    except (TypeError, ValueError):
        blur = 3.0

    transparent = str(request.args.get("transparent") or "").lower() in {"1", "true", "yes"}
    include_bg = str(request.args.get("bg", "1")).lower() not in {"0", "false", "no"}

    grid = load_live_grid(data_dir, camera_id)
    bg_frame = load_live_bg(data_dir, camera_id) if (include_bg and not transparent) else None

    png = render_heatmap_png(
        grid,
        colormap=colormap,
        alpha=alpha,
        blur_sigma=blur,
        bg_frame=bg_frame,
        transparent=transparent,
    )
    if not png:
        abort(404)

    headers = {"Cache-Control": "no-store, max-age=0"}
    if str(request.args.get("download") or "").lower() in {"1", "true", "yes"}:
        headers["Content-Disposition"] = f'attachment; filename="heatmap_{camera_id}.png"'
    return Response(png, mimetype="image/png", headers=headers)


@bp.route("/bg/<path:camera_id>.jpg", methods=["GET"])
@login_required
def live_bg(camera_id: str):
    """
    Serve the latest saved reference JPEG frame for a camera.

    Args:
        camera_id: Camera identifier.

    Returns:
        Flask JPEG image response.
    """
    _, manager, _, _ = _get_manager_and_cfg()
    bg_path = live_paths(get_data_dir(manager), camera_id)["bg"]
    if not bg_path.is_file():
        abort(404)
    return send_file(str(bg_path), mimetype="image/jpeg", max_age=0)


@bp.route("/reset/<path:camera_id>", methods=["POST"])
@login_required
def reset_camera(camera_id: str):
    """
    Clear the live heatmap accumulator for a camera and signal the worker.

    Args:
        camera_id: Camera identifier.

    Returns:
        Flask JSON response confirming reset.
    """
    _, manager, _, _ = _get_manager_and_cfg()
    clear_live_files(get_data_dir(manager), camera_id, write_reset_marker=True)
    if manager is not None:
        try:
            manager.publish_event(
                "extension.heatmap.reset",
                {"camera_id": camera_id},
                source_extension="heatmap",
            )
        except Exception:
            pass
    return jsonify({"success": True, "camera_id": camera_id})


@bp.route("/snapshot/<path:camera_id>", methods=["POST"])
@login_required
def create_snapshot(camera_id: str):
    """
    Save the current live heatmap as a persistent snapshot in the database.

    Args:
        camera_id: Camera identifier.

    Returns:
        Flask JSON response with saved snapshot metadata.
    """
    _, manager, _, db_manager = _get_manager_and_cfg()
    if manager is None or db_manager is None:
        return jsonify({"success": False, "error": "Service unavailable"}), 503

    body = request.get_json(silent=True) or {}
    saved = save_snapshot_to_db(
        manager,
        camera_id,
        trigger="manual",
        colormap=body.get("colormap"),
        alpha=body.get("alpha"),
        blur_sigma=body.get("blur"),
    )
    if saved is None:
        return jsonify({"success": False, "error": "No heatmap data available for this camera yet."}), 404
    return jsonify({"success": True, "snapshot": saved})


@bp.route("/snapshots", methods=["GET"])
@login_required
def list_snapshots():
    """Return saved heatmap snapshots as JSON."""
    _, _, _, db_manager = _get_manager_and_cfg()
    if db_manager is None:
        return jsonify({"success": False, "error": "Database unavailable"}), 503

    camera_id = str(request.args.get("camera_id") or "").strip()
    try:
        limit = max(1, min(200, int(request.args.get("limit", 50))))
    except (TypeError, ValueError):
        limit = 50

    with db_manager.session_scope() as session:
        q = session.query(HeatmapSnapshot)
        if camera_id:
            q = q.filter(HeatmapSnapshot.camera_id == camera_id)
        rows = q.order_by(HeatmapSnapshot.id.desc()).limit(limit).all()
        items = [
            {
                "id": r.id,
                "camera_id": r.camera_id,
                "counter_id": r.counter_id,
                "trigger": r.trigger,
                "colormap": r.colormap,
                "frames_processed": r.frames_processed,
                "active_frames": r.active_frames,
                "motion_ratio": r.motion_ratio,
                "peak_value": r.peak_value,
                "created_at": r.created_at.isoformat(timespec="seconds") if r.created_at else None,
                "image_url": f"/extensions/heatmap/snapshots/{r.id}/image.png",
            }
            for r in rows
        ]

    return jsonify({"success": True, "items": items})


@bp.route("/snapshots/<int:snapshot_id>/image.png", methods=["GET"])
@login_required
def snapshot_image(snapshot_id: int):
    """
    Serve a saved snapshot PNG image.

    Args:
        snapshot_id: Database ID of the heatmap snapshot.

    Returns:
        Flask PNG image response.
    """
    _, manager, _, db_manager = _get_manager_and_cfg()
    if db_manager is None:
        abort(503)

    with db_manager.session_scope() as session:
        row = session.query(HeatmapSnapshot).filter_by(id=snapshot_id).first()
        if row is None:
            abort(404)
        filename = row.image_filename

    snap_dir = snapshots_dir(get_data_dir(manager)).resolve()
    target = (snap_dir / Path(filename).name).resolve()
    if snap_dir not in target.parents or not target.is_file():
        abort(404)

    headers = {}
    if str(request.args.get("download") or "").lower() in {"1", "true", "yes"}:
        headers["Content-Disposition"] = f'attachment; filename="heatmap_snapshot_{snapshot_id}.png"'
    resp = send_file(str(target), mimetype="image/png")
    for k, v in headers.items():
        resp.headers[k] = v
    return resp


@bp.route("/snapshots/<int:snapshot_id>", methods=["DELETE"])
@login_required
def delete_snapshot(snapshot_id: int):
    """
    Delete a saved snapshot row and its image files from disk.

    Args:
        snapshot_id: Database ID of the heatmap snapshot.

    Returns:
        Flask JSON response confirming deletion.
    """
    _, manager, _, db_manager = _get_manager_and_cfg()
    if db_manager is None:
        return jsonify({"success": False, "error": "Database unavailable"}), 503

    snap_dir = snapshots_dir(get_data_dir(manager)).resolve()
    img_name = None
    bg_name = None
    with db_manager.acquire_write_lock():
        with db_manager.session_scope() as session:
            row = session.query(HeatmapSnapshot).filter_by(id=snapshot_id).first()
            if row is None:
                return jsonify({"success": False, "error": "Snapshot not found"}), 404
            img_name = row.image_filename
            bg_name = row.bg_filename
            session.delete(row)

    for fname in (img_name, bg_name):
        if fname:
            target = (snap_dir / Path(fname).name).resolve()
            if snap_dir in target.parents and target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass

    return jsonify({"success": True, "id": snapshot_id})
