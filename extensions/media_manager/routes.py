# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""HTTP routes owned by the Media Manager extension."""
from __future__ import annotations

import json
import tempfile
from datetime import datetime

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file

from extensions.media_manager.storage_service import (
    PRIMARY_FOLDERS,
    collect_zip_candidates,
    delete_files,
    get_file_meta,
    get_or_create_thumbnail,
    list_folders,
    list_items,
    resolve_playable_video,
    resolve_storage_path,
    write_zip_archive,
)
from system.auth import login_required
from system.utils.app_context import get_app_context

bp = Blueprint("media_manager", __name__)


def _get_config():
    """
    Get the application configuration.

    Returns:
        Application configuration.
    """
    context = get_app_context() or {}
    cfg = context.get("config")
    return cfg


def _parse_bool(val: str | None, default: bool = False) -> bool:
    """
    Parse a boolean value from a string.

    Args:
        val: String value to parse.
        default: Default value if parsing fails.

    Returns:
        Parsed boolean value.
    """
    if val is None:
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


@bp.route("/", methods=["GET"])
@login_required
def browser():
    """
    Render the Media Manager page.

    Returns:
        Rendered Media Manager page.
    """
    return render_template(
        "extension_ui/media_manager/pages/browser.html",
        primary_folders=list(PRIMARY_FOLDERS),
    )


@bp.route("/api/folders", methods=["GET"])
@login_required
def api_folders():
    """
    Return folder tree and counts inside ``storage``.

    Returns:
        Folder tree and counts.
    """
    include_all = _parse_bool(request.args.get("include_all"), False)
    include_other = _parse_bool(request.args.get("include_other"), False)
    data = list_folders(
        include_all=include_all,
        include_other=include_other,
        config=_get_config(),
    )
    return jsonify({"ok": True, **data})


@bp.route("/api/items", methods=["GET"])
@login_required
def api_items():
    """
    Return paginated list of files inside ``storage``.

    Returns:
        Paginated list of files.
    """
    folder = str(request.args.get("folder") or "")
    include_all = _parse_bool(request.args.get("include_all"), False)
    include_other = _parse_bool(request.args.get("include_other"), False)
    filter_type = str(request.args.get("type") or "all")
    query = str(request.args.get("q") or "")
    sort = str(request.args.get("sort") or "date_desc")
    try:
        page = int(request.args.get("page") or 1)
    except ValueError:
        page = 1
    try:
        per_page = int(request.args.get("per_page") or 48)
    except ValueError:
        per_page = 48

    data = list_items(
        folder=folder,
        include_all=include_all,
        include_other=include_other,
        filter_type=filter_type,
        query=query,
        sort=sort,
        page=page,
        per_page=per_page,
        config=_get_config(),
    )
    return jsonify({"ok": True, **data})


@bp.route("/api/meta", methods=["GET"])
@login_required
def api_meta():
    """
    Return detailed metadata for a single file inside ``storage``.

    Returns:
        Detailed metadata for the file.
    """
    rel_path = request.args.get("path") or ""
    meta = get_file_meta(rel_path, config=_get_config())
    if meta is None:
        return jsonify({"ok": False, "error": "File not found"}), 404
    return jsonify({"ok": True, "item": meta})


@bp.route("/file", methods=["GET"])
@login_required
def serve_file():
    """
    Serve or download a file strictly inside ``storage``.

    Returns:
        Served or downloaded file.
    """
    rel_path = request.args.get("path") or ""
    download = _parse_bool(request.args.get("download"), False)
    resolved = resolve_storage_path(rel_path, allow_root=False, must_exist=True)
    if resolved is None:
        abort(404)
    full_path, _norm_rel = resolved
    if not full_path.is_file():
        abort(404)
    return send_file(
        full_path,
        as_attachment=download,
        download_name=full_path.name,
        conditional=True,
    )


@bp.route("/video", methods=["GET"])
@login_required
def serve_video():
    """
    Serve a browser-playable video stream for a video inside ``storage``.

    Returns:
        Browser-playable video stream for the video.
    """
    rel_path = request.args.get("path") or ""
    playable = resolve_playable_video(rel_path)
    if playable is None or not playable.is_file():
        abort(404)
    return send_file(playable, conditional=True)


@bp.route("/thumb", methods=["GET"])
@login_required
def serve_thumb():
    """
    Serve a cached JPEG thumbnail/poster for an image or video inside ``storage``.

    Returns:
        Cached JPEG thumbnail/poster for the image or video.
    """
    rel_path = request.args.get("path") or ""
    thumb = get_or_create_thumbnail(rel_path)
    if thumb is None or not thumb.is_file():
        abort(404)
    resp = send_file(thumb, conditional=True)
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@bp.route("/api/delete", methods=["POST"])
@login_required
def api_delete():
    """
    Delete one or more files strictly inside ``storage``.

    Returns:
        Result of the deletion operation.
    """
    payload = request.get_json(silent=True) or {}
    paths = payload.get("paths")
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not paths:
        return jsonify({"ok": False, "error": "No files specified"}), 400

    result = delete_files(paths)
    return jsonify({"ok": True, **result})


@bp.route("/api/download-zip", methods=["POST"])
@login_required
def api_download_zip():
    """
    Download multiple selected files from ``storage`` as a ZIP archive.

    Returns:
        ZIP archive of the selected files.
    """
    paths: list[str] = []
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        raw = payload.get("paths")
        if isinstance(raw, list):
            paths = [str(p) for p in raw]
    else:
        raw_json = request.form.get("paths_json")
        if raw_json:
            try:
                parsed = json.loads(raw_json)
                if isinstance(parsed, list):
                    paths = [str(p) for p in parsed]
            except (ValueError, TypeError):
                return jsonify({"ok": False, "error": "Invalid paths payload"}), 400
        else:
            paths = request.form.getlist("paths")

    items, err = collect_zip_candidates(paths)
    if err:
        return jsonify({"ok": False, "error": err}), 400

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_name = f"storage_media_{stamp}.zip"

    tmp = tempfile.TemporaryFile()
    try:
        write_zip_archive(items, tmp)
        tmp.seek(0)
        resp = send_file(
            tmp,
            mimetype="application/zip",
            as_attachment=True,
            download_name=archive_name,
        )
        return resp
    except Exception:
        tmp.close()
        raise
