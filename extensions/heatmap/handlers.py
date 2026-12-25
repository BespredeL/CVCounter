# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Main-process event handlers and snapshot persistence for the heatmap extension."""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from extensions.heatmap.engine import (
    clear_live_files,
    live_paths,
    load_live_bg,
    load_live_grid,
    load_live_meta,
    normalize_colormap,
    render_heatmap_png,
    safe_camera_key,
    snapshots_dir,
)
from extensions.heatmap.models import HeatmapSnapshot
from system.db.models.cvcounter import CVCounter
from system.utils.logger import Logger


def _parse_iso(value: Any) -> datetime | None:
    """
    Parse ISO date string.

    Args:
        value: Value.

    Returns:
        ISO date string.
    """
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def get_data_dir(manager: Any) -> Path:
    """
    Resolve the heatmap extension data directory.

    Args:
        manager: Manager.

    Returns:
        Heatmap extension data directory.
    """
    if manager is not None and hasattr(manager, "data_dir"):
        try:
            return Path(manager.data_dir("heatmap"))
        except Exception:
            pass
    root = getattr(manager, "data_root", None) or Path("storage") / "extensions"
    return Path(root) / "heatmap"


def save_snapshot_to_db(
    manager: Any,
    camera_id: str,
    *,
    trigger: str = "manual",
    counter_id: int | None = None,
    colormap: str | None = None,
    alpha: float | None = None,
    blur_sigma: float | None = None,
) -> dict[str, Any] | None:
    """
    Render and persist the current live heatmap for a camera into DB and disk.

    Args:
        manager: Manager.
        camera_id: Camera ID.
        trigger: Trigger.
        counter_id: Counter ID.
        colormap: Colormap.
        alpha: Alpha.
        blur_sigma: Blur sigma.

    Returns:
        Dictionary containing the snapshot information.
    """
    db_manager = getattr(manager, "db_manager", None)
    if db_manager is None:
        return None

    data_dir = get_data_dir(manager)
    grid = load_live_grid(data_dir, camera_id)
    meta = load_live_meta(data_dir, camera_id)
    if grid is None or grid.size == 0:
        return None

    bg_frame = load_live_bg(data_dir, camera_id)
    cfg = {}
    if hasattr(manager, "settings_registry") and hasattr(manager, "config"):
        try:
            raw_cfg = manager.config.read_config() if hasattr(manager.config, "read_config") else {}
            g_cfg, c_cfg = manager.settings_registry.runtime_settings("heatmap", raw_cfg)
            cfg = dict(g_cfg or {})
            cam_override = (c_cfg or {}).get(camera_id, {})
            if isinstance(cam_override, dict):
                for k, v in cam_override.items():
                    if v is not None and v != "":
                        cfg[k] = v
        except Exception:
            pass

    cmap = normalize_colormap(colormap or cfg.get("colormap", "inferno"))
    alpha_val = float(alpha if alpha is not None else cfg.get("overlay_alpha", 0.65))
    blur_val = float(blur_sigma if blur_sigma is not None else cfg.get("blur_sigma", 3.0))

    png_bytes = render_heatmap_png(
        grid,
        colormap=cmap,
        alpha=alpha_val,
        blur_sigma=blur_val,
        bg_frame=bg_frame,
        transparent=False,
    )
    if not png_bytes:
        return None

    snap_dir = snapshots_dir(data_dir)
    snap_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    cam_key = safe_camera_key(camera_id)
    img_filename = f"{cam_key}_{ts}.png"
    (snap_dir / img_filename).write_bytes(png_bytes)

    bg_filename = None
    live_bg = live_paths(data_dir, camera_id)["bg"]
    if live_bg.is_file():
        bg_filename = f"{cam_key}_{ts}_bg.jpg"
        try:
            shutil.copy2(str(live_bg), str(snap_dir / bg_filename))
        except OSError:
            bg_filename = None

    row = HeatmapSnapshot(
        camera_id=camera_id[:255],
        counter_id=counter_id,
        trigger=str(trigger or "manual")[:32],
        colormap=cmap,
        image_filename=img_filename,
        bg_filename=bg_filename,
        grid_width=int(grid.shape[1]),
        grid_height=int(grid.shape[0]),
        frames_processed=int(meta.get("frames_processed", 0)),
        active_frames=int(meta.get("active_frames", 0)),
        motion_ratio=float(meta.get("motion_ratio", 0.0)),
        peak_value=float(meta.get("peak_value", 0.0)),
        period_start=_parse_iso(meta.get("started_at")),
        period_end=datetime.now(),
        created_at=datetime.now(),
    )

    with db_manager.acquire_write_lock():
        with db_manager.session_scope() as session:
            session.add(row)
            session.flush()
            result = {
                "id": row.id,
                "camera_id": row.camera_id,
                "counter_id": row.counter_id,
                "trigger": row.trigger,
                "colormap": row.colormap,
                "image_url": f"/extensions/heatmap/snapshots/{row.id}/image.png",
                "frames_processed": row.frames_processed,
                "active_frames": row.active_frames,
                "motion_ratio": row.motion_ratio,
                "peak_value": row.peak_value,
                "created_at": row.created_at.isoformat(timespec="seconds"),
            }

    try:
        manager.publish_event(
            "extension.heatmap.snapshot_saved",
            result,
            source_extension="heatmap",
        )
    except Exception:
        pass

    return result


def _camera_setting(manager: Any, camera_id: str, key: str, default: Any) -> Any:
    """
    Get a camera setting.

    Args:
        manager: Manager.
        camera_id: Camera ID.
        key: Key.
        default: Default value.

    Returns:
        Camera setting.
    """
    try:
        raw_cfg = manager.config.read_config() if hasattr(manager, "config") and manager.config else {}
        g_cfg, c_cfg = manager.settings_registry.runtime_settings("heatmap", raw_cfg)
        cam = (c_cfg or {}).get(camera_id, {})
        if isinstance(cam, dict) and cam.get(key) is not None and cam.get(key) != "":
            return cam.get(key)
        return (g_cfg or {}).get(key, default)
    except Exception:
        return default


def _handle_counter_saved(event: dict[str, Any], manager: Any) -> None:
    """
    Save a heatmap snapshot linked to the newly saved report and optionally reset.

    Args:
        event: Event.
        manager: Manager.

    Returns:
        None
    """
    db_manager = getattr(manager, "db_manager", None)
    if db_manager is None:
        return
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return
    camera_id = str(payload.get("camera_id") or payload.get("location") or "").strip()
    if not camera_id:
        return
    if hasattr(manager, "is_enabled_for_camera") and not manager.is_enabled_for_camera("heatmap", camera_id):
        return

    save_on_save = bool(_camera_setting(manager, camera_id, "save_on_counter_saved", True))
    auto_reset = bool(_camera_setting(manager, camera_id, "auto_reset_on_save", False))

    if save_on_save:
        counter_id = None
        try:
            with db_manager.session_scope() as session:
                counter = (
                    session.query(CVCounter)
                    .filter_by(location=camera_id)
                    .order_by(CVCounter.id.desc())
                    .first()
                )
                if counter is not None:
                    counter_id = counter.id
        except Exception:
            counter_id = None

        saved = save_snapshot_to_db(manager, camera_id, trigger="counter_saved", counter_id=counter_id)
        if saved:
            Logger().info(
                f"[extension:heatmap] Saved snapshot #{saved['id']} for report #{counter_id} ({camera_id})"
            )

    if auto_reset:
        clear_live_files(get_data_dir(manager), camera_id, write_reset_marker=True)


def _handle_snapshot_requested(event: dict[str, Any], manager: Any) -> None:
    """
    Persist a periodic snapshot requested by the heatmap worker.

    Args:
        event: Event.
        manager: Manager.

    Returns:
        None
    """
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return
    camera_id = str(payload.get("camera_id") or "").strip()
    if not camera_id:
        return
    trigger = str(payload.get("trigger") or "periodic")
    save_snapshot_to_db(manager, camera_id, trigger=trigger)


def register_event_handlers(manager: Any = None) -> dict[str, Any]:
    """
    Return EventBus patterns mapped to main-process handlers.

    Args:
        manager: Manager.

    Returns:
        EventBus patterns mapped to main-process handlers.
    """
    return {
        "counter.saved": _handle_counter_saved,
        "extension.heatmap.snapshot_requested": _handle_snapshot_requested,
    }
