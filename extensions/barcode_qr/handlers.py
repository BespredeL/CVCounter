# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Main-process event handlers persisting barcode_qr scans into the main database."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from extensions.barcode_qr.models import BarcodeScan
from system.db.models.cvcounter import CVCounter
from system.utils.logger import Logger


def _handle_barcode_scanned(event: dict[str, Any], manager: Any) -> None:
    """
    Persist one scanned barcode/QR event into ``ext_barcode_qr_scans``.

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
    camera_id = str(payload.get("camera_id") or "").strip()
    code = str(payload.get("code") or "").strip()
    if not camera_id or not code:
        return
    if hasattr(manager, "is_enabled_for_camera") and not manager.is_enabled_for_camera("barcode_qr", camera_id):
        return

    symbology = str(payload.get("symbology") or "UNKNOWN")[:64]
    source_camera_id = payload.get("source_camera_id")
    bbox = payload.get("bbox")
    raw_ts = payload.get("timestamp")
    try:
        scanned_at = datetime.fromtimestamp(float(raw_ts)) if raw_ts is not None else datetime.now()
    except (TypeError, ValueError, OSError):
        scanned_at = datetime.now()

    with db_manager.acquire_write_lock():
        with db_manager.session_scope() as session:
            session.add(BarcodeScan(
                camera_id=camera_id[:255],
                counter_id=None,
                code=code[:512],
                symbology=symbology,
                source_camera_id=str(source_camera_id)[:255] if source_camera_id else None,
                bbox=json.dumps(bbox) if bbox is not None else None,
                scanned_at=scanned_at,
            ))


def _handle_counter_saved(event: dict[str, Any], manager: Any) -> None:
    """
    Attach unlinked scans of a camera to its newly saved CVCounter report.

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

    with db_manager.acquire_write_lock():
        with db_manager.session_scope() as session:
            counter = (
                session.query(CVCounter)
                .filter_by(location=camera_id)
                .order_by(CVCounter.id.desc())
                .first()
            )
            if counter is None:
                return
            updated = (
                session.query(BarcodeScan)
                .filter(
                    BarcodeScan.camera_id == camera_id,
                    BarcodeScan.counter_id.is_(None),
                )
                .update({BarcodeScan.counter_id: counter.id}, synchronize_session=False)
            )
            if updated:
                Logger().info(
                    f"[extension:barcode_qr] Linked {updated} scan(s) to report #{counter.id} ({camera_id})"
                )


def register_event_handlers(manager: Any = None) -> dict[str, Any]:
    """
    Return EventBus patterns mapped to main-process handlers.

    Args:
        manager: Manager.

    Returns:
        EventBus patterns mapped to main-process handlers.
    """
    return {
        "extension.barcode_qr.barcode_scanned": _handle_barcode_scanned,
        "counter.saved": _handle_counter_saved,
    }
