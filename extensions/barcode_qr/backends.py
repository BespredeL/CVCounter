# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Fast barcode & QR decoder backed by zxing-cpp with OpenCV QR fallback."""
from __future__ import annotations

from typing import Any

import numpy as np


class BarcodeQRBackend:
    """
    Decode QR codes and linear/2D barcodes from OpenCV BGR frames.

    Uses ``zxing-cpp`` (C++ library, no system DLLs) when installed for fast
    multi-format decoding (QR, EAN-13, EAN-8, UPC-A/E, Code 128/39/93,
    DataMatrix, PDF417, Aztec, ITF). Automatically falls back to OpenCV's
    built-in ``QRCodeDetector`` (QR only) if ``zxing-cpp`` is missing.
    """

    def __init__(self, *, formats: list[str] | tuple[str, ...] | None = None) -> None:
        """
        Initialize the decoder backend.

        Args:
            formats: List of human-readable barcode formats to decode (e.g. "QRCode", "EAN13", "Code128", "DataMatrix").

        Returns:
            None
        """
        import os
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
        os.environ.setdefault("MKL_NUM_THREADS", "1")

        self.engine = "none"
        self._zxing: Any = None
        self._zxing_formats: Any = None
        self._cv2_qr: Any = None
        self._cv2: Any = None

        try:
            import cv2
            # Keep the worker off the cores needed by camera counters and the web server.
            cv2.setNumThreads(1)
            self._cv2 = cv2
        except ImportError:
            self._cv2 = None

        try:
            import zxingcpp  # type: ignore[import-not-found]
            self._zxing = zxingcpp
            self.engine = "zxing-cpp"
            self._zxing_formats = self._resolve_formats(zxingcpp, formats)
        except ImportError:
            if self._cv2 is not None and hasattr(self._cv2, "QRCodeDetector"):
                self._cv2_qr = self._cv2.QRCodeDetector()
                self.engine = "opencv-qr"

    @staticmethod
    def _resolve_formats(zxingcpp: Any, formats: list[str] | tuple[str, ...] | None) -> Any:
        """
        Resolve human-readable format names into a zxing-cpp BarcodeFormat bitmask.

        Args:
            zxingcpp: zxing-cpp module.
            formats: List of human-readable barcode formats to decode (e.g. "QRCode", "EAN13", "Code128", "DataMatrix").

        Returns:
            zxing-cpp BarcodeFormat bitmask.
        """
        if not formats:
            return None
        combined = None
        barcode_format = getattr(zxingcpp, "BarcodeFormat", None)
        if barcode_format is None:
            return None
        for raw_name in formats:
            name = str(raw_name).strip()
            if not name:
                continue
            fmt = getattr(barcode_format, name, None)
            if fmt is None:
                continue
            combined = fmt if combined is None else (combined | fmt)
        return combined

    def detect(self, frame: np.ndarray) -> list[dict[str, Any]]:
        """
        Detect and decode barcodes/QR codes in a BGR frame.

        Args:
            frame: BGR frame to detect barcodes/QR codes in.

        Returns:
            List of detected barcodes/QR codes.
        """
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return []

        gray = frame
        if frame.ndim == 3 and self._cv2 is not None:
            gray = self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2GRAY)
        elif frame.ndim == 3:
            gray = np.ascontiguousarray(frame[:, :, 0])

        if self._zxing is not None:
            return self._detect_zxing(gray)
        if self._cv2_qr is not None:
            return self._detect_opencv_qr(gray)
        return []

    def _detect_zxing(self, gray: np.ndarray) -> list[dict[str, Any]]:
        """
        Decode all matching codes via zxing-cpp.

        Args:
            gray: Grayscale frame to detect barcodes/QR codes in.

        Returns:
            List of detected barcodes/QR codes.
        """
        kwargs: dict[str, Any] = {}
        if self._zxing_formats is not None:
            kwargs["formats"] = self._zxing_formats
        try:
            results = self._zxing.read_barcodes(gray, **kwargs)
        except Exception:
            return []
        detections: list[dict[str, Any]] = []
        for item in results or []:
            text = str(getattr(item, "text", "") or "").strip()
            if not text:
                continue
            fmt = getattr(item, "format", None)
            symbology = getattr(fmt, "name", str(fmt or "UNKNOWN")).upper()
            bbox = self._zxing_bbox(getattr(item, "position", None))
            detections.append({
                "text": text,
                "symbology": symbology,
                "bbox": bbox,
            })
        return detections

    @staticmethod
    def _zxing_bbox(position: Any) -> list[int] | None:
        """
        Convert zxing-cpp quad Position into [x1, y1, x2, y2].

        Args:
            position: zxing-cpp quad Position.

        Returns:
            Bounding box [x1, y1, x2, y2].
        """
        if position is None:
            return None
        try:
            points = [
                position.top_left,
                position.top_right,
                position.bottom_right,
                position.bottom_left,
            ]
            xs = [int(p.x) for p in points]
            ys = [int(p.y) for p in points]
            return [min(xs), min(ys), max(xs), max(ys)]
        except Exception:
            return None

    def _detect_opencv_qr(self, gray: np.ndarray) -> list[dict[str, Any]]:
        """
        Fallback QR-only detection via OpenCV.

        Args:
            gray: Grayscale frame to detect QR codes in.

        Returns:
            List of detected QR codes.
        """
        detections: list[dict[str, Any]] = []
        try:
            if hasattr(self._cv2_qr, "detectAndDecodeMulti"):
                ok, texts, points, _ = self._cv2_qr.detectAndDecodeMulti(gray)
                if ok and texts:
                    for idx, raw_text in enumerate(texts):
                        text = str(raw_text or "").strip()
                        if not text:
                            continue
                        bbox = None
                        if points is not None and idx < len(points):
                            pts = np.asarray(points[idx], dtype=float)
                            xs, ys = pts[:, 0], pts[:, 1]
                            bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
                        detections.append({
                            "text": text,
                            "symbology": "QRCODE",
                            "bbox": bbox,
                        })
                    return detections
            text, pts, _ = self._cv2_qr.detectAndDecode(gray)
            text = str(text or "").strip()
            if text:
                bbox = None
                if pts is not None and len(pts) > 0:
                    arr = np.asarray(pts, dtype=float).reshape(-1, 2)
                    xs, ys = arr[:, 0], arr[:, 1]
                    bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
                detections.append({"text": text, "symbology": "QRCODE", "bbox": bbox})
        except Exception:
            return []
        return detections

    def close(self) -> None:
        """
        Release decoder references.

        Returns:
            None
        """
        self._zxing = None
        self._cv2_qr = None
