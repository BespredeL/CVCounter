# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Core OpenCV/NumPy heatmap accumulation, persistence and rendering engine."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from system.utils.recognition_zone import (
    ZoneValidationError,
    normalized_zone_to_pixels,
    parse_normalized_zone,
)

COLORMAPS: dict[str, int] = {
    "inferno": cv2.COLORMAP_INFERNO,
    "turbo": getattr(cv2, "COLORMAP_TURBO", cv2.COLORMAP_JET),
    "jet": cv2.COLORMAP_JET,
    "hot": cv2.COLORMAP_HOT,
    "plasma": cv2.COLORMAP_PLASMA,
    "viridis": cv2.COLORMAP_VIRIDIS,
    "magma": cv2.COLORMAP_MAGMA,
}

SUPPORTED_COLORMAPS = tuple(COLORMAPS.keys())

_SAFE_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def safe_camera_key(camera_id: str) -> str:
    """
    Return a filesystem-safe deterministic key for a camera identifier.

    Args:
        camera_id: Camera ID.

    Returns:
        Filesystem-safe deterministic key for a camera identifier.
    """
    raw = str(camera_id or "default").strip() or "default"
    slug = _SAFE_RE.sub("_", raw).strip("_")[:48] or "cam"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return f"{slug}_{digest}"


def normalize_colormap(name: Any, default: str = "inferno") -> str:
    """
    Return a validated colormap name.

    Args:
        name: Name.
        default: Default colormap name.

    Returns:
        Validated colormap name.
    """
    candidate = str(name or "").strip().lower()
    if candidate in COLORMAPS:
        return candidate
    return default if default in COLORMAPS else "inferno"


def live_paths(data_dir: str | Path, camera_id: str) -> dict[str, Path]:
    """
    Return live accumulator file paths for a camera.

    Args:
        data_dir: Data directory.
        camera_id: Camera ID.

    Returns:
        Live accumulator file paths for a camera.
    """
    base = Path(data_dir) / "live"
    key = safe_camera_key(camera_id)
    return {
        "dir": base,
        "grid": base / f"{key}.npy",
        "bg": base / f"{key}_bg.jpg",
        "meta": base / f"{key}.json",
        "reset_marker": Path(data_dir) / "control" / f"{key}.reset",
    }


def snapshots_dir(data_dir: str | Path) -> Path:
    """
    Return the snapshots directory path.

    Args:
        data_dir: Data directory.

    Returns:
        Snapshots directory path.
    """
    return Path(data_dir) / "snapshots"


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """
    Atomic write bytes to a file.

    Args:
        path: File path.
        data: Bytes.

    Returns:
        None
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _atomic_save_npy(path: Path, array: np.ndarray) -> None:
    """
    Atomic save NumPy array to a file.

    Args:
        path: File path.
        array: NumPy array.

    Returns:
        None
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.npy")
    np.save(str(tmp), array.astype(np.float32, copy=False))
    os.replace(tmp, path)


def build_zone_mask(zone_cfg: Any, width: int, height: int) -> np.ndarray | None:
    """
    Build a uint8 binary mask (0/1) for a normalized polygon zone, or None.

    Args:
        zone_cfg: Zone configuration.
        width: Width.
        height: Height.

    Returns:
        Uint8 binary mask (0/1) for a normalized polygon zone, or None.
    """
    if not zone_cfg:
        return None
    try:
        points = parse_normalized_zone(zone_cfg)
    except ZoneValidationError:
        return None
    if not points or len(points) < 3:
        return None
    pixel_points = normalized_zone_to_pixels(points, width, height)
    if not pixel_points:
        return None
    mask = np.zeros((height, width), dtype=np.uint8)
    contour = np.array(pixel_points, dtype=np.int32).reshape((-1, 1, 2))
    cv2.fillPoly(mask, [contour], 1)
    return mask


class CameraHeatmapState:
    """Incremental motion heatmap accumulator for a single camera."""

    def __init__(
        self,
        camera_id: str,
        *,
        width: int = 160,
        height: int = 90,
        motion_threshold: int = 25,
        decay_per_minute: float = 0.0,
        zone: Any = None,
    ) -> None:
        """
        Initialize the CameraHeatmapState.

        Args:
            camera_id: Camera ID.
            width: Heatmap grid width in pixels.
            height: Heatmap grid height in pixels.
            motion_threshold: Sensitivity threshold for motion detection.
            decay_per_minute: Exponential decay factor applied per minute.
            zone: Optional normalized polygon zone restricting accumulation.

        Returns:
            None
        """
        self.camera_id = camera_id
        self.width = max(40, min(640, int(width)))
        self.height = max(30, min(360, int(height)))
        self.motion_threshold = max(5, min(100, int(motion_threshold)))
        self.decay_per_minute = max(0.0, min(0.99, float(decay_per_minute)))
        self.zone = zone

        self.grid = np.zeros((self.height, self.width), dtype=np.float32)
        self._mask: np.ndarray | None = build_zone_mask(zone, self.width, self.height)
        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=300,
            varThreshold=max(8.0, float(self.motion_threshold)),
            detectShadows=False,
        )
        self._kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._last_bg_frame: np.ndarray | None = None
        self._last_update_mono: float | None = None
        self._last_persist_mono: float = 0.0
        self._last_emit_mono: float = 0.0
        self._last_snapshot_mono: float = 0.0
        self._dirty = False

        self.frames_processed = 0
        self.active_frames = 0
        self.last_motion_ratio = 0.0
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self.updated_at = self.started_at

    def configure(
        self,
        *,
        width: int | None = None,
        height: int | None = None,
        motion_threshold: int | None = None,
        decay_per_minute: float | None = None,
        zone: Any = None,
    ) -> None:
        """
        Update runtime parameters without losing accumulated grid unless resized.

        Args:
            width: Width.
            height: Height.
            motion_threshold: Motion threshold.
            decay_per_minute: Decay per minute.
            zone: Zone.

        Returns:
            None
        """
        if width is not None and height is not None:
            new_w = max(40, min(640, int(width)))
            new_h = max(30, min(360, int(height)))
            if new_w != self.width or new_h != self.height:
                self.grid = cv2.resize(self.grid, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
                self.width = new_w
                self.height = new_h
                self._mask = build_zone_mask(zone if zone is not None else self.zone, self.width, self.height)

        if motion_threshold is not None:
            new_thr = max(5, min(100, int(motion_threshold)))
            if new_thr != self.motion_threshold:
                self.motion_threshold = new_thr
                self._bg_subtractor.setVarThreshold(max(8.0, float(new_thr)))

        if decay_per_minute is not None:
            self.decay_per_minute = max(0.0, min(0.99, float(decay_per_minute)))

        if zone != self.zone:
            self.zone = zone
            self._mask = build_zone_mask(zone, self.width, self.height)

    def reset(self) -> None:
        """
        Clear accumulated heatmap values and statistics.

        Returns:
            None
        """
        self.grid.fill(0.0)
        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=300,
            varThreshold=max(8.0, float(self.motion_threshold)),
            detectShadows=False,
        )
        self.frames_processed = 0
        self.active_frames = 0
        self.last_motion_ratio = 0.0
        self._last_update_mono = None
        now_iso = datetime.now().isoformat(timespec="seconds")
        self.started_at = now_iso
        self.updated_at = now_iso
        self._dirty = True

    def load_from_disk(self, data_dir: str | Path) -> bool:
        """
        Restore previously persisted grid and metadata if compatible.

        Args:
            data_dir: Data directory.

        Returns:
            True if successfully restored, False otherwise.
        """
        paths = live_paths(data_dir, self.camera_id)
        if not paths["grid"].is_file():
            return False
        try:
            loaded = np.load(str(paths["grid"]))
            if loaded.ndim != 2 or loaded.size == 0:
                return False
            loaded = loaded.astype(np.float32, copy=False)
            if loaded.shape != (self.height, self.width):
                loaded = cv2.resize(loaded, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            self.grid = np.nan_to_num(loaded, nan=0.0, posinf=0.0, neginf=0.0)
            np.maximum(self.grid, 0.0, out=self.grid)
            if paths["meta"].is_file():
                meta = json.loads(paths["meta"].read_text(encoding="utf-8"))
                self.frames_processed = int(meta.get("frames_processed", 0))
                self.active_frames = int(meta.get("active_frames", 0))
                self.last_motion_ratio = float(meta.get("motion_ratio", 0.0))
                if meta.get("started_at"):
                    self.started_at = str(meta["started_at"])
                if meta.get("updated_at"):
                    self.updated_at = str(meta["updated_at"])
            return True
        except Exception:
            return False

    def process_frame(self, frame: np.ndarray, *, now_mono: float | None = None) -> dict[str, Any]:
        """
        Update the accumulator with a single BGR video frame.

        Args:
            frame: BGR video frame.
            now_mono: Current time in monotonic seconds.

        Returns:
            Dictionary containing the accumulator's metadata.
        """
        if now_mono is None:
            now_mono = time.monotonic()

        if self.decay_per_minute > 0.0 and self._last_update_mono is not None:
            elapsed_min = max(0.0, (now_mono - self._last_update_mono) / 60.0)
            if elapsed_min > 0.0:
                factor = float((1.0 - self.decay_per_minute) ** elapsed_min)
                self.grid *= factor
        self._last_update_mono = now_mono

        small = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)

        fg_mask = self._bg_subtractor.apply(gray_blur)
        _, binary = cv2.threshold(fg_mask, 127, 1, cv2.THRESH_BINARY)
        cleaned = cv2.morphologyEx(binary, cv2.MORPH_OPEN, self._kernel)

        # Ignore the first few warmup frames while MOG2 initializes its background model.
        self.frames_processed += 1
        motion_ratio = 0.0
        if self.frames_processed > 3:
            if self._mask is not None:
                cleaned = cleaned * self._mask
                denom = max(1, int(np.count_nonzero(self._mask)))
            else:
                denom = self.width * self.height

            active_pixels = int(np.count_nonzero(cleaned))
            motion_ratio = active_pixels / float(denom)

            if active_pixels > 0:
                self.grid += cleaned.astype(np.float32)
                self.active_frames += 1

        self.last_motion_ratio = motion_ratio
        self._last_bg_frame = frame
        self.updated_at = datetime.now().isoformat(timespec="seconds")
        self._dirty = True
        return self.metadata()

    def metadata(self) -> dict[str, Any]:
        """
        Return JSON-serializable summary metadata for this camera heatmap.

        Returns:
            Dictionary containing the accumulator's metadata.
        """
        peak = float(self.grid.max()) if self.grid.size else 0.0
        total = float(self.grid.sum()) if self.grid.size else 0.0
        return {
            "camera_id": self.camera_id,
            "grid_width": self.width,
            "grid_height": self.height,
            "frames_processed": self.frames_processed,
            "active_frames": self.active_frames,
            "motion_ratio": round(self.last_motion_ratio, 5),
            "peak_value": round(peak, 3),
            "total_energy": round(total, 2),
            "decay_per_minute": self.decay_per_minute,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
        }

    def persist(self, data_dir: str | Path, *, force: bool = False, max_bg_width: int = 960) -> bool:
        """
        Atomically persist grid, metadata and reference frame JPEG to disk.

        Args:
            data_dir: Data directory.
            force: Force persist.
            max_bg_width: Maximum background width.

        Returns:
            True if successfully persisted, False otherwise.
        """
        if not force and not self._dirty:
            return False
        paths = live_paths(data_dir, self.camera_id)
        try:
            _atomic_save_npy(paths["grid"], self.grid)
            meta_bytes = json.dumps(self.metadata(), ensure_ascii=False).encode("utf-8")
            _atomic_write_bytes(paths["meta"], meta_bytes)
            if self._last_bg_frame is not None:
                bg = self._last_bg_frame
                h, w = bg.shape[:2]
                if w > max_bg_width:
                    scale = max_bg_width / float(w)
                    bg = cv2.resize(bg, (max_bg_width, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
                ok, buf = cv2.imencode(".jpg", bg, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                if ok:
                    _atomic_write_bytes(paths["bg"], buf.tobytes())
            self._dirty = False
            self._last_persist_mono = time.monotonic()
            return True
        except Exception:
            return False


def clear_live_files(data_dir: str | Path, camera_id: str, *, write_reset_marker: bool = True) -> None:
    """
    Clear persisted live heatmap files for a camera and optionally signal the worker.

    Args:
        data_dir: Data directory.
        camera_id: Camera ID.
        write_reset_marker: Write reset marker.

    Returns:
        None
    """
    paths = live_paths(data_dir, camera_id)
    for key in ("grid", "meta"):
        try:
            if paths[key].exists():
                paths[key].unlink()
        except OSError:
            pass
    if write_reset_marker:
        try:
            paths["reset_marker"].parent.mkdir(parents=True, exist_ok=True)
            paths["reset_marker"].write_text(str(time.time()), encoding="utf-8")
        except OSError:
            pass


def load_live_grid(data_dir: str | Path, camera_id: str) -> np.ndarray | None:
    """
    Load the current live float32 heatmap grid for a camera, or None.

    Args:
        data_dir: Data directory.
        camera_id: Camera ID.

    Returns:
        Current live float32 heatmap grid for a camera, or None.
    """
    paths = live_paths(data_dir, camera_id)
    if not paths["grid"].is_file():
        return None
    try:
        arr = np.load(str(paths["grid"]))
        if arr.ndim != 2 or arr.size == 0:
            return None
        return np.nan_to_num(arr.astype(np.float32, copy=False), nan=0.0, posinf=0.0, neginf=0.0)
    except Exception:
        return None


def load_live_meta(data_dir: str | Path, camera_id: str) -> dict[str, Any]:
    """
    Load persisted live metadata for a camera, or return an empty default dict.

    Args:
        data_dir: Data directory.
        camera_id: Camera ID.

    Returns:
        Persisted live metadata for a camera, or an empty default dict.
    """
    paths = live_paths(data_dir, camera_id)
    if not paths["meta"].is_file():
        return {
            "camera_id": camera_id,
            "frames_processed": 0,
            "active_frames": 0,
            "motion_ratio": 0.0,
            "peak_value": 0.0,
            "total_energy": 0.0,
            "started_at": None,
            "updated_at": None,
        }
    try:
        return json.loads(paths["meta"].read_text(encoding="utf-8"))
    except Exception:
        return {"camera_id": camera_id, "frames_processed": 0, "active_frames": 0}


def load_live_bg(data_dir: str | Path, camera_id: str) -> np.ndarray | None:
    """
    Load the latest saved BGR reference frame for a camera, or None.

    Args:
        data_dir: Data directory.
        camera_id: Camera ID.

    Returns:
        Latest saved BGR reference frame for a camera, or None.
    """
    paths = live_paths(data_dir, camera_id)
    if not paths["bg"].is_file():
        return None
    try:
        return cv2.imread(str(paths["bg"]), cv2.IMREAD_COLOR)
    except Exception:
        return None


def _normalize_grid(grid: np.ndarray, blur_sigma: float = 3.0) -> np.ndarray:
    """
    Smooth and normalize a float32 grid into [0.0, 1.0].

    Args:
        grid: Float32 grid.
        blur_sigma: Blur sigma.

    Returns:
        Smooth and normalized float32 grid.
    """
    arr = np.nan_to_num(grid.astype(np.float32, copy=True), nan=0.0, posinf=0.0, neginf=0.0)
    np.maximum(arr, 0.0, out=arr)
    if arr.size == 0 or float(arr.max()) <= 0.0:
        return np.zeros_like(arr, dtype=np.float32)

    sigma = max(0.0, min(15.0, float(blur_sigma)))
    if sigma > 0.05:
        arr = cv2.GaussianBlur(arr, (0, 0), sigmaX=sigma, sigmaY=sigma)

    nonzero = arr[arr > 0.0]
    if nonzero.size == 0:
        return np.zeros_like(arr, dtype=np.float32)

    ref_max = float(np.percentile(nonzero, 99.5))
    if ref_max <= 1e-6:
        ref_max = float(arr.max())
    if ref_max <= 1e-6:
        return np.zeros_like(arr, dtype=np.float32)

    norm = np.clip(arr / ref_max, 0.0, 1.0)
    return norm


def render_heatmap_png(
    grid: np.ndarray | None,
    *,
    colormap: str = "inferno",
    alpha: float = 0.65,
    blur_sigma: float = 3.0,
    bg_frame: np.ndarray | None = None,
    transparent: bool = False,
    out_size: tuple[int, int] | None = None,
) -> bytes:
    """
    Render a heatmap grid to PNG bytes (standalone, overlaid on bg, or RGBA overlay).

    Args:
        grid: Float32 grid.
        colormap: Colormap.
        alpha: Alpha.
        blur_sigma: Blur sigma.
        bg_frame: Background frame.
        transparent: Transparent.
        out_size: Output size.

    Returns:
        PNG bytes.
    """
    cmap_name = normalize_colormap(colormap)
    cmap_id = COLORMAPS[cmap_name]
    alpha_val = max(0.1, min(1.0, float(alpha)))

    if out_size is not None:
        target_w, target_h = max(40, int(out_size[0])), max(30, int(out_size[1]))
    elif bg_frame is not None:
        target_h, target_w = bg_frame.shape[:2]
    else:
        target_w, target_h = 640, 360

    if grid is None or grid.size == 0 or float(np.nanmax(grid)) <= 0.0:
        if transparent:
            empty = np.zeros((target_h, target_w, 4), dtype=np.uint8)
            ok, buf = cv2.imencode(".png", empty)
            return buf.tobytes() if ok else b""
        if bg_frame is not None:
            resized_bg = (
                bg_frame
                if (bg_frame.shape[1] == target_w and bg_frame.shape[0] == target_h)
                else cv2.resize(bg_frame, (target_w, target_h), interpolation=cv2.INTER_AREA)
            )
            ok, buf = cv2.imencode(".png", resized_bg)
            return buf.tobytes() if ok else b""
        empty_rgb = np.full((target_h, target_w, 3), 18, dtype=np.uint8)
        ok, buf = cv2.imencode(".png", empty_rgb)
        return buf.tobytes() if ok else b""

    norm = _normalize_grid(grid, blur_sigma=blur_sigma)
    resized_norm = cv2.resize(norm, (target_w, target_h), interpolation=cv2.INTER_CUBIC)
    resized_norm = np.clip(resized_norm, 0.0, 1.0)
    uint8_map = (resized_norm * 255.0).astype(np.uint8)
    colored = cv2.applyColorMap(uint8_map, cmap_id)

    if transparent:
        # Low-activity cells fade smoothly to transparent so the underlying video/image stays crisp.
        a = np.clip((resized_norm - 0.03) / 0.25, 0.0, 1.0) * alpha_val
        a_uint8 = (a * 255.0).astype(np.uint8)
        bgra = np.dstack((colored, a_uint8))
        ok, buf = cv2.imencode(".png", bgra)
        return buf.tobytes() if ok else b""

    if bg_frame is not None:
        resized_bg = (
            bg_frame
            if (bg_frame.shape[1] == target_w and bg_frame.shape[0] == target_h)
            else cv2.resize(bg_frame, (target_w, target_h), interpolation=cv2.INTER_AREA)
        )
        # Weight heat color smoothly by local intensity so cold regions keep natural background.
        weight = (np.clip((resized_norm - 0.02) / 0.22, 0.0, 1.0) * alpha_val)[..., None]
        blended = (
            resized_bg.astype(np.float32) * (1.0 - weight)
            + colored.astype(np.float32) * weight
        ).astype(np.uint8)
        ok, buf = cv2.imencode(".png", blended)
        return buf.tobytes() if ok else b""

    ok, buf = cv2.imencode(".png", colored)
    return buf.tobytes() if ok else b""
