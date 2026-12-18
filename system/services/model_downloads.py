# -*- coding: utf-8 -*-
# ! python3

"""Background downloads of official YOLO weights for first-run setup."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, Optional

from system.training.yolo_trainer import OFFICIAL_BASE_MODELS, download_base_model
from system.utils.paths import get_project_root

_LOCK = threading.Lock()
_JOBS: Dict[str, Dict[str, Any]] = {}


def _relative(path: Path) -> str:
    root = Path(get_project_root()).resolve()
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _public(job: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "status": job.get("status") or "idle",
        "model": job.get("model") or "",
        "percent": int(job.get("percent") or 0),
        "message": job.get("message") or "",
        "path": job.get("path") or "",
    }


def download_status(model_name: Optional[str] = None) -> Dict[str, Any]:
    """Return the latest download job, or one model when a name is given."""
    with _LOCK:
        if model_name:
            job = _JOBS.get(Path(model_name).name)
            return _public(job) if job else {"status": "idle", "model": Path(model_name).name, "percent": 0, "message": "", "path": ""}
        running = [job for job in _JOBS.values() if job.get("status") == "running"]
        if running:
            return _public(running[-1])
        if _JOBS:
            return _public(list(_JOBS.values())[-1])
    return {"status": "idle", "model": "", "percent": 0, "message": "", "path": ""}


def start_download(model_name: str) -> Dict[str, Any]:
    """
    Start a background download of one official YOLO checkpoint.

    Args:
        model_name: File name such as ``yolo11n.pt``.

    Returns:
        Dict with ``ok`` and the job snapshot. ``ok`` is false when the name is not in the catalog.
    """
    clean_name = Path(model_name or "").name
    if clean_name not in OFFICIAL_BASE_MODELS:
        return {"ok": False, "error": "Unknown model"}

    with _LOCK:
        current = _JOBS.get(clean_name)
        if current and current.get("status") == "running":
            return {"ok": True, "already_running": True, **_public(current)}
        job = {
            "status": "running",
            "model": clean_name,
            "percent": 0,
            "message": "",
            "path": "",
        }
        _JOBS[clean_name] = job

    def _on_progress(payload: Dict[str, Any]) -> None:
        with _LOCK:
            current_job = _JOBS.get(clean_name)
            if not current_job or current_job.get("status") not in ("running",):
                return
            current_job["percent"] = int(payload.get("percent") or payload.get("progress") or 0)
            current_job["message"] = str(payload.get("message") or "")

    def _worker() -> None:
        try:
            saved = download_base_model(clean_name, progress_callback=_on_progress)
            with _LOCK:
                _JOBS[clean_name].update({
                    "status": "done",
                    "percent": 100,
                    "path": _relative(Path(saved)),
                    "message": "",
                })
        except Exception as exc:
            with _LOCK:
                _JOBS[clean_name].update({
                    "status": "error",
                    "message": str(exc),
                })

    threading.Thread(target=_worker, daemon=True, name=f"SetupModelDownload-{clean_name}").start()
    return {"ok": True, "already_running": False, **_public(job)}
