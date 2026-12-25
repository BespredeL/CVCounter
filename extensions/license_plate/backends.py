# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""FastALPR adapter backed by ONNX Runtime and fast-plate-ocr."""
from __future__ import annotations

import os
from typing import Any

import numpy as np


def _confidence_value(value: Any) -> float:
    """
    Normalize scalar, sequence, or NumPy per-character OCR confidence.

    Args:
        value: The value to normalize.

    Returns:
        The normalized confidence value.
    """
    if value is None:
        return 0.0

    try:
        values = np.asarray(value, dtype=float)
        if values.size == 0:
            return 0.0
        confidence = float(values.mean())
    except (TypeError, ValueError):
        return 0.0

    if not np.isfinite(confidence):
        return 0.0

    return max(0.0, min(1.0, confidence))


class FastALPRBackend:
    """
    Run plate detection and plate-specific OCR with FastALPR.

    Models are downloaded by FastALPR on first initialization and cached by the
    underlying libraries. No user-supplied .pt weights or Tesseract executable
    are required.
    """

    def __init__(
            self,
            *,
            detector_model: str = "yolo-v9-t-384-license-plate-end2end",
            ocr_model: str = "cct-s-v2-global-model",
            device: str = "cpu",
            confidence: float = 0.25,
    ) -> None:
        """
        Initialize the FastALPR backend.

        Args:
            detector_model: The model to use for plate detection.
            ocr_model: The model to use for plate-specific OCR.
            device: The device to use for inference.
            confidence: The confidence threshold for plate detection.

        Returns:
            None
        """
        # Keep the plate worker off the cores the camera and web process need.
        # These are read when ONNX Runtime creates its thread pool.
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
        os.environ.setdefault("MKL_NUM_THREADS", "1")

        try:
            import onnxruntime as ort
            from fast_alpr import ALPR
        except ImportError as exc:
            raise RuntimeError(
                f"FastALPR import failed ({type(exc).__name__}: {exc}). "
                "Run: pip install -r extensions/license_plate/requirements.txt"
            ) from exc

        if device not in {"cpu", "cuda", "auto"}:
            raise ValueError("ANPR device must be cpu, cuda, or auto")

        def session_options():
            """
            Build single-threaded ONNX Runtime session options.

            Returns:
                Configured ONNX Runtime SessionOptions instance.
            """
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            return options

        if device == "cpu":
            detector_providers = ["CPUExecutionProvider"]
        else:
            detector_providers = [
                "CUDAExecutionProvider",
                "CPUExecutionProvider",
            ]

        self._alpr = ALPR(
            detector_model=detector_model,
            ocr_model=ocr_model,
            detector_conf_thresh=float(confidence),
            detector_providers=detector_providers,
            detector_sess_options=session_options(),
            ocr_device=device,
            ocr_sess_options=session_options(),
        )
        self.device = device

    def detect(self, frame: np.ndarray) -> list[dict[str, Any]]:
        """
        Return normalized plate detections from an OpenCV BGR frame.

        Args:
            frame: The frame to detect plates in.

        Returns:
            A list of normalized plate detections.
        """
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return []

        results = self._alpr.predict(frame)
        detections: list[dict[str, Any]] = []
        for result in results or []:
            detection = getattr(result, "detection", None)
            ocr = getattr(result, "ocr", None)
            if detection is None or ocr is None:
                continue

            box = getattr(detection, "bounding_box", None)
            text = str(getattr(ocr, "text", "") or "").strip()
            if box is None or not text:
                continue

            detections.append({
                "bbox": (
                    float(box.x1), float(box.y1),
                    float(box.x2), float(box.y2),
                ),
                "text": text,
                "detector_confidence": float(getattr(detection, "confidence", 0.0) or 0.0),
                "ocr_confidence": _confidence_value(getattr(ocr, "confidence", 0.0)),
            })
        return detections

    def close(self) -> None:
        """
        Release the adapter reference; ONNX sessions are process-local.

        Returns:
            None
        """
        self._alpr = None
