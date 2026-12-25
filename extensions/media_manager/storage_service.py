# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Sandboxed storage browser and file operations for the Media Manager extension."""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import cv2

from system.utils.bytesize import format_bytes
from system.utils.logger import Logger
from system.utils.paths import get_project_root, resolve_project_path
from system.utils.saved_media import (
    ensure_video_poster,
    ensure_web_playable_video,
    web_cache_dir_for_location,
)

PRIMARY_FOLDERS: tuple[str, ...] = (
    "saved_images",
    "saved_recordings",
    "counter_previews",
    "media",
)

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".avi", ".mkv", ".mov", ".webm", ".m4v"})
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

# Internal thumbnail cache directory inside storage; skipped during scans.
THUMB_CACHE_REL = "extensions/media_manager/thumbs"

# Safety limits for ZIP archive creation.
MAX_ZIP_FILES = 500
MAX_ZIP_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB

_logger = Logger()
_thumb_locks: dict[str, threading.Lock] = {}
_thumb_locks_guard = threading.Lock()
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _format_size(num_bytes: int) -> str:
    """
    Format a size in bytes into a human-readable string.

    Args:
        num_bytes: Number of bytes.

    Returns:
        Human-readable string.
    """
    return format_bytes(
        int(max(0, num_bytes)),
        places={"B": 0, "KB": 1, "MB": 1, "GB": 1},
        units=("B", "KB", "MB", "GB"),
    )


def _thumb_lock(key: str) -> threading.Lock:
    """
    Get a lock for a thumbnail cache key.

    Args:
        key: Key.

    Returns:
        Lock.
    """
    with _thumb_locks_guard:
        lock = _thumb_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _thumb_locks[key] = lock
        return lock


def get_storage_root(storage_root: Optional[Path] = None) -> Path:
    """
    Return the canonical absolute path to the project's ``storage`` folder.

    Args:
        storage_root: Storage root.

    Returns:
        Canonical absolute path to the project's ``storage`` folder.
    """
    if storage_root is not None:
        return Path(storage_root).resolve()
    root = get_project_root()
    return Path(resolve_project_path("storage", str(root))).resolve()


def normalize_rel_path(raw: str | None) -> Optional[str]:
    """
    Normalize a relative POSIX path inside ``storage``, rejecting unsafe inputs.
    Returns ``""`` for an empty string (referring to the ``storage`` root itself),
    or ``None`` if the path is invalid or attempts directory traversal.

    Args:
        raw: Raw path.

    Returns:
        Normalized path.
    """
    if raw is None:
        return ""
    if not isinstance(raw, str):
        return None
    if "\x00" in raw:
        return None

    text = raw.strip().replace("\\", "/")
    if not text:
        return ""
    if text.startswith("/") or _WINDOWS_DRIVE_RE.match(text):
        return None

    parts: list[str] = []
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None
        parts.append(part)

    return "/".join(parts)


def resolve_storage_path(
    rel_path: str | None,
    *,
    storage_root: Optional[Path] = None,
    allow_root: bool = False,
    must_exist: bool = True,
) -> Optional[tuple[Path, str]]:
    """
    Safely resolve a relative path strictly inside ``storage``.

    Blocks absolute paths, ``..`` traversal, and symlinks escaping ``storage``.
    Returns ``(resolved_path, normalized_rel_path)`` or ``None`` if rejected.

    Args:
        rel_path: Relative path.
        storage_root: Storage root.
        allow_root: Allow root.
        must_exist: Must exist.

    Returns:
        Tuple containing the resolved path and normalized relative path.
    """
    norm = normalize_rel_path(rel_path)
    if norm is None:
        return None
    if not norm and not allow_root:
        return None

    root = get_storage_root(storage_root)
    if not norm:
        if must_exist and not root.exists():
            return None
        return root, ""

    # Verify each intermediate component is not a symlink escaping storage_root.
    current = root
    for part in norm.split("/"):
        current = current / part
        if current.is_symlink():
            try:
                target_resolved = current.resolve()
                target_resolved.relative_to(root)
            except (OSError, ValueError):
                return None

    try:
        resolved = current.resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None

    if must_exist and not resolved.exists():
        return None
    return resolved, norm


def classify_media_type(filename: str) -> str:
    """
    Return ``'image'``, ``'video'``, or ``'other'`` based on file extension.

    Args:
        filename: Filename.

    Returns:
        Media type.
    """
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    return "other"


def _is_inside_thumb_cache(rel_path: str) -> bool:
    """
    Check if a path is inside the thumbnail cache.

    Args:
        rel_path: Relative path.

    Returns:
        True if the path is inside the thumbnail cache, False otherwise.
    """
    return rel_path == THUMB_CACHE_REL or rel_path.startswith(f"{THUMB_CACHE_REL}/")


def _extract_location(rel_path: str) -> str:
    """
    Extract camera/location key for known counter folders.

    Args:
        rel_path: Relative path.

    Returns:
        Camera/location key.
    """
    parts = rel_path.split("/")
    if len(parts) >= 3 and parts[0] in ("saved_images", "saved_recordings", "saved_recordings_web"):
        return parts[1]
    return ""


def _location_display_map(config: Any) -> dict[str, str]:
    """
    Build a mapping from location/camera key to human-readable name from config.

    Args:
        config: Configuration.

    Returns:
        Mapping from location/camera key to human-readable name.
    """
    mapping: dict[str, str] = {}
    if not config:
        return mapping
    data: Any = config
    if hasattr(config, "read_config"):
        try:
            data = config.read_config()
        except Exception:
            return mapping
    if not isinstance(data, dict):
        return mapping
    cameras = data.get("cameras")
    if isinstance(cameras, dict):
        for key, val in cameras.items():
            if not key:
                continue
            label = str(key)
            if isinstance(val, dict):
                name = val.get("name") or val.get("title") or val.get("label")
                if name and str(name).strip():
                    label = str(name).strip()
            mapping[str(key)] = label
    return mapping


def _matches_filters(
    *,
    name: str,
    rel_path: str,
    media_type: str,
    include_other: bool,
    filter_type: str,
    query_lower: str,
) -> bool:
    """
    Check if a file matches the filters.

    Args:
        name: Name.
        rel_path: Relative path.
        media_type: Media type.
        include_other: Include other.
        filter_type: Filter type.
        query_lower: Query lower.

    Returns:
        True if the file matches the filters, False otherwise.
    """
    if not include_other and media_type == "other":
        return False
    if filter_type in ("image", "video", "other") and media_type != filter_type:
        return False
    if query_lower:
        if query_lower not in name.lower() and query_lower not in rel_path.lower():
            return False
    return True


def _iter_storage_files(
    root: Path,
    *,
    include_all: bool,
    folder_filter: str = "",
):
    """
    Yield ``(entry_path, rel_path, stat_result)`` for files inside ``storage`` safely.

    Args:
        root: Root.
        include_all: Include all.
        folder_filter: Folder filter.

    Returns:
        Generator yielding tuples of (entry_path, rel_path, stat_result).
    """
    if not root.is_dir():
        return

    if folder_filter:
        resolved_pair = resolve_storage_path(folder_filter, storage_root=root, allow_root=True, must_exist=True)
        if resolved_pair is None:
            return
        start_dir, norm_folder = resolved_pair
        if not start_dir.is_dir():
            return
        # Disallow browsing non-primary folders when include_all is False.
        if not include_all and norm_folder:
            top = norm_folder.split("/")[0]
            if top not in PRIMARY_FOLDERS:
                return
        scan_roots = [(start_dir, norm_folder)]
    else:
        scan_roots = []
        if include_all:
            scan_roots.append((root, ""))
        else:
            for name in PRIMARY_FOLDERS:
                candidate = root / name
                if candidate.is_dir():
                    scan_roots.append((candidate, name))

    for base_dir, base_rel in scan_roots:
        stack = [(base_dir, base_rel)]
        while stack:
            current_dir, current_rel = stack.pop()
            try:
                with os.scandir(current_dir) as it:
                    for entry in it:
                        entry_rel = f"{current_rel}/{entry.name}" if current_rel else entry.name
                        if _is_inside_thumb_cache(entry_rel):
                            continue
                        try:
                            if entry.is_symlink():
                                target = Path(entry.path).resolve()
                                target.relative_to(root)
                                if not target.exists():
                                    continue
                                is_dir = target.is_dir()
                                is_file = target.is_file()
                                st = target.stat()
                            else:
                                is_dir = entry.is_dir(follow_symlinks=False)
                                is_file = entry.is_file(follow_symlinks=False)
                                st = entry.stat(follow_symlinks=False) if is_file else None
                        except (OSError, ValueError):
                            continue

                        if is_dir:
                            stack.append((Path(entry.path), entry_rel))
                        elif is_file and st is not None:
                            yield Path(entry.path), entry_rel, st
            except OSError:
                continue


def list_folders(
    *,
    include_all: bool = False,
    include_other: bool = False,
    storage_root: Optional[Path] = None,
    config: Any = None,
) -> dict[str, Any]:
    """
    Build folder summary grouped by top-level category and subfolder.

    Args:
        include_all: Include all.
        include_other: Include other.
        storage_root: Storage root.
        config: Configuration.

    Returns:
        Folder summary grouped by top-level category and subfolder.
    """
    root = get_storage_root(storage_root)
    loc_map = _location_display_map(config)

    categories: dict[str, dict[str, Any]] = {}

    def ensure_category(cat: str) -> dict[str, Any]:
        """
        Return or initialize the folder summary entry for a category.

        Args:
            cat: Top-level category folder name.

        Returns:
            Category summary dictionary.
        """
        info = categories.get(cat)
        if info is None:
            info = {
                "name": cat,
                "path": cat,
                "is_primary": cat in PRIMARY_FOLDERS,
                "count": 0,
                "size": 0,
                "subfolders": {},
            }
            categories[cat] = info
        return info

    if root.is_dir():
        for name in PRIMARY_FOLDERS:
            if (root / name).is_dir():
                ensure_category(name)

    total_count = 0
    total_size = 0
    root_files_count = 0
    root_files_size = 0

    for _path, rel_path, st in _iter_storage_files(root, include_all=include_all):
        media_type = classify_media_type(rel_path)
        if not include_other and media_type == "other":
            continue

        parts = rel_path.split("/")
        size = int(st.st_size)
        total_count += 1
        total_size += size

        if len(parts) == 1:
            root_files_count += 1
            root_files_size += size
            continue

        cat = parts[0]
        cat_info = ensure_category(cat)
        cat_info["count"] += 1
        cat_info["size"] += size

        if len(parts) > 2:
            sub_rel = "/".join(parts[1:-1])
            full_sub_path = f"{cat}/{sub_rel}"
            sub_info = cat_info["subfolders"].get(full_sub_path)
            if sub_info is None:
                loc_key = parts[1] if cat in ("saved_images", "saved_recordings", "saved_recordings_web") else ""
                sub_info = {
                    "name": sub_rel,
                    "path": full_sub_path,
                    "location": loc_key,
                    "display_name": loc_map.get(loc_key, sub_rel) if loc_key else sub_rel,
                    "count": 0,
                    "size": 0,
                }
                cat_info["subfolders"][full_sub_path] = sub_info
            sub_info["count"] += 1
            sub_info["size"] += size

    # Order: primary folders first in canonical order, then extra folders alphabetically.
    ordered: list[dict[str, Any]] = []
    primary_order = {name: idx for idx, name in enumerate(PRIMARY_FOLDERS)}
    for cat_name in sorted(
        categories.keys(),
        key=lambda c: (0, primary_order[c]) if c in primary_order else (1, c.lower()),
    ):
        info = categories[cat_name]
        if not info["is_primary"] and info["count"] == 0:
            continue
        subs = sorted(info["subfolders"].values(), key=lambda s: s["path"].lower())
        for s in subs:
            s["size_label"] = _format_size(s["size"])
        ordered.append({
            "name": info["name"],
            "path": info["path"],
            "is_primary": info["is_primary"],
            "count": info["count"],
            "size": info["size"],
            "size_label": _format_size(info["size"]),
            "subfolders": subs,
        })

    return {
        "folders": ordered,
        "root_files": {
            "count": root_files_count,
            "size": root_files_size,
            "size_label": _format_size(root_files_size),
        },
        "total_count": total_count,
        "total_size": total_size,
        "total_size_label": _format_size(total_size),
    }


def list_items(
    *,
    folder: str = "",
    include_all: bool = False,
    include_other: bool = False,
    filter_type: str = "all",
    query: str = "",
    sort: str = "date_desc",
    page: int = 1,
    per_page: int = 48,
    storage_root: Optional[Path] = None,
    config: Any = None,
) -> dict[str, Any]:
    """
    List paginated, filtered, sorted files inside ``storage``.

    Args:
        folder: Folder.
        include_all: Include all.
        include_other: Include other.
        filter_type: Filter type.
        query: Query.
        sort: Sort.
        page: Page.
        per_page: Per page.
        storage_root: Storage root.
        config: Configuration.

    Returns:
        List of paginated, filtered, sorted files inside ``storage``.
    """
    root = get_storage_root(storage_root)
    norm_folder = normalize_rel_path(folder)
    if norm_folder is None:
        return {
            "items": [],
            "total": 0,
            "total_size": 0,
            "total_size_label": _format_size(0),
            "page": 1,
            "per_page": per_page,
            "pages": 1,
            "folder": "",
        }

    filter_type = (filter_type or "all").strip().lower()
    if filter_type not in ("all", "image", "video", "other"):
        filter_type = "all"

    query_lower = (query or "").strip().lower()
    per_page = max(1, min(200, int(per_page or 48)))
    page = max(1, int(page or 1))

    loc_map = _location_display_map(config)
    records: list[tuple[str, str, str, os.stat_result]] = []
    total_size = 0

    for _path, rel_path, st in _iter_storage_files(
        root,
        include_all=include_all,
        folder_filter=norm_folder,
    ):
        name = rel_path.rsplit("/", 1)[-1]
        media_type = classify_media_type(name)
        if not _matches_filters(
            name=name,
            rel_path=rel_path,
            media_type=media_type,
            include_other=include_other,
            filter_type=filter_type,
            query_lower=query_lower,
        ):
            continue
        records.append((name, rel_path, media_type, st))
        total_size += int(st.st_size)

    if sort == "date_asc":
        records.sort(key=lambda r: (r[3].st_mtime, r[1].lower()))
    elif sort == "name_asc":
        records.sort(key=lambda r: r[0].lower())
    elif sort == "name_desc":
        records.sort(key=lambda r: r[0].lower(), reverse=True)
    elif sort == "size_desc":
        records.sort(key=lambda r: (r[3].st_size, r[3].st_mtime), reverse=True)
    elif sort == "size_asc":
        records.sort(key=lambda r: (r[3].st_size, r[0].lower()))
    else:
        sort = "date_desc"
        records.sort(key=lambda r: (r[3].st_mtime, r[1].lower()), reverse=True)

    total = len(records)
    pages = max(1, (total + per_page - 1) // per_page)
    if page > pages:
        page = pages
    start = (page - 1) * per_page
    slice_records = records[start:start + per_page]

    items: list[dict[str, Any]] = []
    for name, rel_path, media_type, st in slice_records:
        parts = rel_path.split("/")
        category = parts[0] if len(parts) > 1 else ""
        subfolder = "/".join(parts[1:-1]) if len(parts) > 2 else ""
        location = _extract_location(rel_path)
        mtime = datetime.fromtimestamp(st.st_mtime)
        items.append({
            "name": name,
            "path": rel_path,
            "ext": Path(name).suffix.lower(),
            "media_type": media_type,
            "category": category,
            "is_primary": category in PRIMARY_FOLDERS,
            "subfolder": subfolder,
            "location": location,
            "location_label": loc_map.get(location, location) if location else "",
            "size": int(st.st_size),
            "size_label": _format_size(int(st.st_size)),
            "mtime": float(st.st_mtime),
            "mtime_label": mtime.strftime("%d.%m.%Y %H:%M:%S"),
        })

    return {
        "items": items,
        "total": total,
        "total_size": total_size,
        "total_size_label": _format_size(total_size),
        "page": page,
        "per_page": per_page,
        "pages": pages,
        "folder": norm_folder,
        "sort": sort,
    }


def get_file_meta(
    rel_path: str,
    *,
    storage_root: Optional[Path] = None,
    config: Any = None,
) -> Optional[dict[str, Any]]:
    """
    Return detailed metadata for a single file inside `storage`.

    Args:
        rel_path: Relative path.
        storage_root: Storage root.
        config: Configuration.

    Returns:
        Detailed metadata for a single file inside `storage`.
    """
    resolved_pair = resolve_storage_path(rel_path, storage_root=storage_root, allow_root=False, must_exist=True)
    if resolved_pair is None:
        return None
    full_path, norm_rel = resolved_pair
    if not full_path.is_file():
        return None

    st = full_path.stat()
    parts = norm_rel.split("/")
    category = parts[0] if len(parts) > 1 else ""
    subfolder = "/".join(parts[1:-1]) if len(parts) > 2 else ""
    location = _extract_location(norm_rel)
    loc_map = _location_display_map(config)
    media_type = classify_media_type(full_path.name)
    mime_type, _ = mimetypes.guess_type(full_path.name)
    mtime = datetime.fromtimestamp(st.st_mtime)

    info: dict[str, Any] = {
        "name": full_path.name,
        "path": norm_rel,
        "ext": full_path.suffix.lower(),
        "media_type": media_type,
        "mime_type": mime_type or "application/octet-stream",
        "category": category,
        "is_primary": category in PRIMARY_FOLDERS,
        "subfolder": subfolder,
        "location": location,
        "location_label": loc_map.get(location, location) if location else "",
        "size": int(st.st_size),
        "size_label": _format_size(int(st.st_size)),
        "mtime": float(st.st_mtime),
        "mtime_label": mtime.strftime("%d.%m.%Y %H:%M:%S"),
        "width": None,
        "height": None,
        "duration_sec": None,
        "fps": None,
    }

    if media_type == "image":
        try:
            img = cv2.imread(str(full_path), cv2.IMREAD_UNCHANGED)
            if img is not None:
                h, w = img.shape[:2]
                info["width"] = int(w)
                info["height"] = int(h)
        except Exception:
            pass
    elif media_type == "video":
        try:
            cap = cv2.VideoCapture(str(full_path))
            if cap.isOpened():
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
                frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                if w > 0 and h > 0:
                    info["width"] = w
                    info["height"] = h
                if fps > 0:
                    info["fps"] = round(fps, 2)
                    if frames > 0:
                        info["duration_sec"] = round(frames / fps, 1)
                cap.release()
        except Exception:
            pass

    return info


def _thumb_cache_path(rel_path: str, storage_root: Path) -> Path:
    """
    Get the path to the thumbnail cache for a given relative path.

    Args:
        rel_path: Relative path.
        storage_root: Storage root.

    Returns:
        Path to the thumbnail cache for the given relative path.
    """
    digest = hashlib.sha1(rel_path.encode("utf-8", errors="ignore")).hexdigest()
    return storage_root / THUMB_CACHE_REL / f"{digest}.jpg"


def get_or_create_thumbnail(
    rel_path: str,
    *,
    storage_root: Optional[Path] = None,
    max_width: int = 480,
) -> Optional[Path]:
    """
    Return a cached JPEG thumbnail/poster path for an image or video inside `storage`.

    Args:
        rel_path: Relative path.
        storage_root: Storage root.
        max_width: Max width.

    Returns:
        Path to the cached JPEG thumbnail/poster for the given relative path.
    """
    root = get_storage_root(storage_root)
    resolved_pair = resolve_storage_path(rel_path, storage_root=root, allow_root=False, must_exist=True)
    if resolved_pair is None:
        return None
    full_path, norm_rel = resolved_pair
    if not full_path.is_file():
        return None

    media_type = classify_media_type(full_path.name)
    if media_type == "video" and norm_rel.startswith("saved_recordings/"):
        location = _extract_location(norm_rel)
        if location and storage_root is None:
            poster = ensure_video_poster(full_path, location)
            if poster is not None and poster.is_file():
                return poster

    if media_type == "image":
        # Small images can be served directly without re-encoding.
        try:
            if full_path.stat().st_size <= 220_000 and full_path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                return full_path
        except OSError:
            pass

    if media_type not in ("image", "video"):
        return None

    cache_file = _thumb_cache_path(norm_rel, root)
    try:
        if cache_file.is_file() and cache_file.stat().st_mtime >= full_path.stat().st_mtime and cache_file.stat().st_size > 0:
            return cache_file
    except OSError:
        pass

    lock = _thumb_lock(str(full_path))
    with lock:
        try:
            if cache_file.is_file() and cache_file.stat().st_mtime >= full_path.stat().st_mtime and cache_file.stat().st_size > 0:
                return cache_file
        except OSError:
            pass

        frame = None
        if media_type == "image":
            frame = cv2.imread(str(full_path))
        elif media_type == "video":
            cap = cv2.VideoCapture(str(full_path))
            if cap.isOpened():
                ok, probed = cap.read()
                if ok and probed is not None:
                    frame = probed
                cap.release()

        if frame is None:
            return full_path if media_type == "image" else None

        h, w = frame.shape[:2]
        if w > max_width:
            scale = max_width / float(w)
            frame = cv2.resize(frame, (max_width, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)

        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            if cv2.imwrite(str(cache_file), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80]):
                return cache_file
        except Exception as exc:
            _logger.debug(f"[media_manager] Thumbnail write failed for {norm_rel}: {exc}")

        return full_path if media_type == "image" else None


def resolve_playable_video(
    rel_path: str,
    *,
    storage_root: Optional[Path] = None,
) -> Optional[Path]:
    """
    Return a browser-playable video path for a video file inside `storage`.

    Args:
        rel_path: Relative path.
        storage_root: Storage root.

    Returns:
        Path to the browser-playable video for the given relative path.
    """
    root = get_storage_root(storage_root)
    resolved_pair = resolve_storage_path(rel_path, storage_root=root, allow_root=False, must_exist=True)
    if resolved_pair is None:
        return None
    full_path, norm_rel = resolved_pair
    if not full_path.is_file():
        return None
    if classify_media_type(full_path.name) != "video":
        return None

    if norm_rel.startswith("saved_recordings/") and storage_root is None:
        location = _extract_location(norm_rel)
        if location:
            try:
                return ensure_web_playable_video(full_path, location)
            except Exception as exc:
                _logger.debug(f"[media_manager] Video transcode fallback for {norm_rel}: {exc}")
    return full_path


def delete_files(
    rel_paths: list[str],
    *,
    storage_root: Optional[Path] = None,
) -> dict[str, Any]:
    """
    Delete one or more regular files strictly inside `storage`.

    Args:
        rel_paths: List of relative paths.
        storage_root: Storage root.

    Returns:
        Dictionary containing the deleted paths, failed paths, and freed bytes.
    """
    root = get_storage_root(storage_root)
    deleted: list[str] = []
    failed: list[str] = []
    freed_bytes = 0

    for raw in rel_paths:
        if not isinstance(raw, str) or not raw.strip():
            continue
        resolved_pair = resolve_storage_path(raw, storage_root=root, allow_root=False, must_exist=True)
        if resolved_pair is None:
            failed.append(raw)
            continue
        full_path, norm_rel = resolved_pair
        if not full_path.is_file():
            failed.append(norm_rel)
            continue
        if _is_inside_thumb_cache(norm_rel):
            failed.append(norm_rel)
            continue

        try:
            file_size = int(full_path.stat().st_size)
            stem = full_path.stem
            full_path.unlink()
            deleted.append(norm_rel)
            freed_bytes += file_size
            _logger.info(f"[media_manager] Deleted storage file: {norm_rel}")
        except OSError as exc:
            _logger.error(f"[media_manager] Failed to delete {norm_rel}: {exc}")
            failed.append(norm_rel)
            continue

        # Clean up cached thumbnail generated by Media Manager.
        try:
            thumb = _thumb_cache_path(norm_rel, root)
            if thumb.is_file():
                thumb.unlink(missing_ok=True)
        except OSError:
            pass

        # Clean up web transcode/poster cache for saved_recordings.
        if norm_rel.startswith("saved_recordings/") and storage_root is None:
            location = _extract_location(norm_rel)
            if location:
                try:
                    cache_dir = web_cache_dir_for_location(location)
                    if cache_dir.is_dir():
                        for suffix in (".web.mp4", ".web.webm", ".poster.jpg"):
                            cached = cache_dir / f"{stem}{suffix}"
                            if cached.is_file():
                                cached.unlink(missing_ok=True)
                except OSError:
                    pass

    return {
        "deleted": deleted,
        "failed": failed,
        "freed_bytes": freed_bytes,
        "freed_label": _format_size(freed_bytes),
    }


def collect_zip_candidates(
    rel_paths: list[str],
    *,
    storage_root: Optional[Path] = None,
    max_files: int = MAX_ZIP_FILES,
    max_bytes: int = MAX_ZIP_BYTES,
) -> tuple[list[tuple[Path, str]], Optional[str]]:
    """
    Validate selected relative paths for ZIP download.
    Returns `(items, error_message)` where each item is `(abs_path, arcname)`.

    Args:
        rel_paths: List of relative paths.
        storage_root: Storage root.
        max_files: Max files.
        max_bytes: Max bytes.

    Returns:
        Tuple containing the validated items and error message.
    """
    root = get_storage_root(storage_root)
    seen: set[str] = set()
    items: list[tuple[Path, str]] = []
    total_bytes = 0

    for raw in rel_paths:
        if not isinstance(raw, str) or not raw.strip():
            continue
        resolved_pair = resolve_storage_path(raw, storage_root=root, allow_root=False, must_exist=True)
        if resolved_pair is None:
            continue
        full_path, norm_rel = resolved_pair
        if norm_rel in seen or not full_path.is_file() or _is_inside_thumb_cache(norm_rel):
            continue
        try:
            size = int(full_path.stat().st_size)
        except OSError:
            continue
        if len(items) + 1 > max_files:
            return [], f"Too many files selected (max {max_files})."
        if total_bytes + size > max_bytes:
            return [], f"Total archive size exceeds limit ({_format_size(max_bytes)})."
        seen.add(norm_rel)
        items.append((full_path, norm_rel))
        total_bytes += size

    if not items:
        return [], "No valid files selected."
    return items, None


def write_zip_archive(items: list[tuple[Path, str]], fileobj) -> None:
    """
    Write validated `(abs_path, arcname)` pairs into `fileobj` as a ZIP archive.

    Args:
        items: List of tuples containing the absolute path and archive name.
        fileobj: File object to write the ZIP archive to.

    Returns:
        None
    """
    with zipfile.ZipFile(fileobj, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for abs_path, arcname in items:
            try:
                zf.write(abs_path, arcname=arcname)
            except OSError as exc:
                _logger.warning(f"[media_manager] Skipping {arcname} while zipping: {exc}")
