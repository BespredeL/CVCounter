# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""HTTP routes owned by the barcode_qr extension."""
from __future__ import annotations

import csv
import io

from flask import Blueprint, Response, jsonify, render_template, request
from sqlalchemy import func

from extensions.barcode_qr.models import BarcodeScan
from system.auth import login_required
from system.utils.app_context import get_app_context
from system.utils.redact import mask_url

bp = Blueprint("barcode_qr", __name__)


def _query_scans(session, *, camera_id: str = "", search: str = "", only_unlinked: bool = False):
    """
    Query barcode/QR scans from the database.

    Args:
        session: Database session.
        camera_id: Camera ID.
        search: Search query.
        only_unlinked: Only unlinked scans.
    """
    query = session.query(BarcodeScan)
    if camera_id:
        query = query.filter(BarcodeScan.camera_id == camera_id)
    if search:
        query = query.filter(BarcodeScan.code.contains(search))
    if only_unlinked:
        query = query.filter(BarcodeScan.counter_id.is_(None))
    return query.order_by(BarcodeScan.id.desc())


@bp.route("/status", methods=["GET"])
@login_required
def status():
    """
    Return runtime status, decoder engine, frame broker metrics and scan counts.

    Returns:
        Runtime status, decoder engine, frame broker metrics and scan counts.
    """
    context = get_app_context()
    manager = context.get("extension_manager") if context else None
    config = context.get("config").read_config() if context and context.get("config") else {}
    db_manager = context.get("db_manager") if context else None
    if manager is None:
        return jsonify({"id": "barcode_qr", "enabled": False, "status": "unavailable"}), 503

    info = next((item for item in manager.list_extensions() if item["id"] == "barcode_qr"), {})
    _, camera_settings = manager.settings_registry.runtime_settings("barcode_qr", config)
    enabled_cameras = sorted(
        camera_id for camera_id, cam_cfg in camera_settings.items() if cam_cfg.get("enabled", False)
    )
    fallback_cameras = {
        camera_id: mask_url(str(camera_settings[camera_id].get("fallback_camera") or "").strip())
        for camera_id in enabled_cameras
        if str(camera_settings[camera_id].get("fallback_camera") or "").strip()
    }

    total_scans = 0
    unlinked_scans = 0
    if db_manager is not None:
        try:
            with db_manager.session_scope() as session:
                total_scans = int(session.query(func.count(BarcodeScan.id)).scalar() or 0)
                unlinked_scans = int(
                    session.query(func.count(BarcodeScan.id))
                    .filter(BarcodeScan.counter_id.is_(None))
                    .scalar()
                    or 0
                )
        except Exception:
            pass

    return jsonify({
        "id": "barcode_qr",
        "enabled": manager.is_enabled("barcode_qr"),
        "status": info.get("status", "unknown"),
        "frame_stats": manager.frame_stats().get("barcode_qr"),
        "cameras": enabled_cameras,
        "fallback_cameras": fallback_cameras,
        "total_scans": total_scans,
        "unlinked_scans": unlinked_scans,
    })


@bp.route("/scans", methods=["GET"])
@login_required
def list_scans():
    """
    Return recent barcode/QR scans as JSON.

    Returns:
        Recent barcode/QR scans as JSON.
    """
    context = get_app_context()
    db_manager = context.get("db_manager") if context else None
    if db_manager is None:
        return jsonify({"success": False, "error": "Database unavailable"}), 503

    camera_id = str(request.args.get("camera_id") or "").strip()
    search = str(request.args.get("q") or "").strip()
    only_unlinked = str(request.args.get("unlinked") or "").lower() in {"1", "true", "yes"}
    try:
        limit = max(1, min(500, int(request.args.get("limit", 50))))
    except (TypeError, ValueError):
        limit = 50

    with db_manager.session_scope() as session:
        rows = _query_scans(
            session,
            camera_id=camera_id,
            search=search,
            only_unlinked=only_unlinked,
        ).limit(limit).all()

        stats_q = session.query(
            func.count(BarcodeScan.id),
            func.count(func.distinct(BarcodeScan.code)),
        )
        if camera_id:
            stats_q = stats_q.filter(BarcodeScan.camera_id == camera_id)
        if only_unlinked:
            stats_q = stats_q.filter(BarcodeScan.counter_id.is_(None))
        total_count, unique_count = stats_q.one()

        items = [
            {
                "id": row.id,
                "camera_id": row.camera_id,
                "counter_id": row.counter_id,
                "code": row.code,
                "symbology": row.symbology,
                "source_camera_id": row.source_camera_id,
                "scanned_at": row.scanned_at.strftime("%Y-%m-%d %H:%M:%S") if row.scanned_at else None,
            }
            for row in rows
        ]

    return jsonify({
        "success": True,
        "data": items,
        "meta": {
            "total": int(total_count or 0),
            "unique": int(unique_count or 0),
        },
    })


@bp.route("/export.csv", methods=["GET"])
@login_required
def export_csv():
    """
    Export matching barcode/QR scans as UTF-8 CSV.

    Returns:
        Export matching barcode/QR scans as UTF-8 CSV.
    """
    context = get_app_context()
    db_manager = context.get("db_manager") if context else None
    if db_manager is None:
        return Response("Database unavailable", status=503)

    camera_id = str(request.args.get("camera_id") or "").strip()
    search = str(request.args.get("q") or "").strip()
    only_unlinked = str(request.args.get("unlinked") or "").lower() in {"1", "true", "yes"}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "camera_id", "counter_id", "code", "symbology", "source_camera_id", "scanned_at"])

    with db_manager.session_scope() as session:
        rows = _query_scans(
            session,
            camera_id=camera_id,
            search=search,
            only_unlinked=only_unlinked,
        ).limit(50000).all()
        for row in rows:
            writer.writerow([
                row.id,
                row.camera_id,
                row.counter_id if row.counter_id is not None else "",
                row.code,
                row.symbology,
                row.source_camera_id or "",
                row.scanned_at.strftime("%Y-%m-%d %H:%M:%S") if row.scanned_at else "",
            ])

    filename = f"barcode_scans_{camera_id or 'all'}.csv"
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@bp.route("/", methods=["GET"])
@login_required
def journal_page():
    """
    Render the searchable barcode/QR scan journal page.

    Returns:
        Render the searchable barcode/QR scan journal page.
    """
    context = get_app_context()
    db_manager = context.get("db_manager") if context else None
    camera_id = str(request.args.get("camera_id") or "").strip()
    search = str(request.args.get("q") or "").strip()
    only_unlinked = str(request.args.get("unlinked") or "").lower() in {"1", "true", "yes"}

    rows = []
    if db_manager is not None:
        with db_manager.session_scope() as session:
            rows = _query_scans(
                session,
                camera_id=camera_id,
                search=search,
                only_unlinked=only_unlinked,
            ).limit(200).all()
            session.expunge_all()

    return render_template(
        "extension_ui/barcode_qr/pages/journal.html",
        scans=rows,
        camera_id=camera_id,
        search=search,
        only_unlinked=only_unlinked,
        locations=list(context.get("locations") or []) if context else [],
    )
