# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Process-isolated FastALPR module for CVCounter."""
from __future__ import annotations

import queue
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from modules.license_plate.backends import FastALPRBackend
from system.modules.contracts import FramePacket, ModuleContext


def normalize_plate_text(value: str) -> str:
    """Keep Latin/Cyrillic letters and digits, normalize case and whitespace."""
    return "".join(character for character in str(value).upper() if character.isalnum())


class LicensePlateModule:
    """Recognize vehicle plates from frames supplied by CVCounter's FrameBroker."""

    def __init__(
        self,
        backend: Any = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.context: ModuleContext | None = None
        self.backend = backend
        self._clock = clock
        self._last_seen: dict[tuple[str, str], float] = {}
        self._cooldown = 2.0
        self._min_ocr_confidence = 0.0
        self._min_plate_width = 80
        self._detect_every_n_frames = 1
        self._processed_frames: dict[str, int] = {}

    def initialize(self, context: ModuleContext) -> None:
        self.context = context
        settings = dict(context.config)
        self._cooldown = max(0.0, float(settings.get("duplicate_cooldown", 3.0)))
        self._min_ocr_confidence = min(1.0, max(0.0, float(settings.get("min_ocr_confidence", 0.25))))
        self._detect_every_n_frames = max(1, min(30, int(settings.get("detect_every_n_frames", 1))))

        if self.backend is None:
            self.backend = FastALPRBackend(
                detector_model=str(settings.get("detector_model", "yolo-v9-t-384-license-plate-end2end")),
                ocr_model=str(settings.get("ocr_model", "cct-s-v2-global-model")),
                device=str(settings.get("device", "cpu")),
                confidence=float(settings.get("min_confidence", 0.25)),
            )

    def run(self, stop_event: Any, emit: Callable[[dict[str, Any]], None]) -> None:
        if self.context is None:
            raise RuntimeError("Module must be initialized before run()")
        if self.context.frames is None:
            raise RuntimeError("FrameBroker subscription was not provided")

        emit({
            "type": "ready",
            "message": "FastALPR is ready",
            "detector_model": self.context.config.get("detector_model"),
            "ocr_model": self.context.config.get("ocr_model"),
        })
        while not stop_event.is_set():
            try:
                packet = self.context.frames.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self.process_packet(packet, emit)
            except Exception as exc:
                emit({
                    "type": "processing_error",
                    "camera_id": getattr(packet, "camera_id", None),
                    "sequence": getattr(packet, "sequence", None),
                    "error": f"{type(exc).__name__}: {exc}",
                })

    def process_packet(
        self,
        packet: FramePacket,
        emit: Callable[[dict[str, Any]], None],
    ) -> int:
        if self.context is None or self.backend is None:
            raise RuntimeError("FastALPR backend is not initialized")

        camera_settings = self.context.camera_settings.get(packet.camera_id, {})
        if not camera_settings.get("enabled", False):
            return 0

        frame = packet.frame
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            return 0

        frame_number = self._processed_frames.get(packet.camera_id, 0) + 1
        self._processed_frames[packet.camera_id] = frame_number
        if (frame_number - 1) % self._detect_every_n_frames:
            return 0

        height, width = frame.shape[:2]
        min_width = int(camera_settings.get("min_plate_width", 80))
        emitted = 0

        for result in self.backend.detect(frame):
            x1, y1, x2, y2 = result["bbox"]
            left = max(0, min(width, int(x1)))
            top = max(0, min(height, int(y1)))
            right = max(0, min(width, int(x2)))
            bottom = max(0, min(height, int(y2)))
            if right <= left or bottom <= top or right - left < min_width:
                continue

            plate = normalize_plate_text(result.get("text", ""))
            ocr_confidence = float(result.get("ocr_confidence", 0.0))
            detector_confidence = float(result.get("detector_confidence", 0.0))
            if len(plate) < 4 or ocr_confidence < self._min_ocr_confidence:
                continue

            now = self._clock()
            identity = (packet.camera_id, plate)
            previous = self._last_seen.get(identity)
            if previous is not None and now - previous < self._cooldown:
                continue
            self._last_seen[identity] = now

            emit({
                "type": "license_plate_recognized",
                "camera_id": packet.camera_id,
                "sequence": int(packet.sequence),
                "timestamp": float(packet.timestamp),
                "plate": plate,
                "detector_confidence": detector_confidence,
                "ocr_confidence": ocr_confidence,
                "bbox": [left, top, right, bottom],
                # Generic counter-field update contract. The core only applies
                # values explicitly whitelisted by the module manifest.
                "field_values": {"plate": plate},
            })
            emitted += 1

        if len(self._last_seen) > 5000:
            cutoff = self._clock() - max(self._cooldown, 60.0)
            self._last_seen = {
                key: seen_at for key, seen_at in self._last_seen.items()
                if seen_at >= cutoff
            }
        return emitted

    def stop(self) -> None:
        """The run loop observes the supervisor's cooperative stop event."""

    def shutdown(self) -> None:
        close = getattr(self.backend, "close", None)
        if callable(close):
            close()
