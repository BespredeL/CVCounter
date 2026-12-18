# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Process-isolated FastALPR extension for CVCounter."""
from __future__ import annotations

import logging
import queue
import re
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from extensions.license_plate.backends import FastALPRBackend
from system.extensions.contracts import FramePacket, ExtensionContext
from system.utils.recognition_zone import (
    ZoneValidationError,
    normalized_zone_to_crop_box,
    normalized_zone_to_pixels,
    parse_normalized_zone,
    point_in_polygon,
)

logger = logging.getLogger(__name__)


def normalize_plate_text(value: str) -> str:
    """
    Keep Latin/Cyrillic letters and digits, normalize case and whitespace.

    Args:
        value: The value to normalize.

    Returns:
        The normalized plate text.
    """
    return "".join(character for character in str(value).upper() if character.isalnum())


class LicensePlateExtension:
    """Recognize vehicle plates from frames supplied by CVCounter's FrameBroker."""

    def __init__(self, backend: Any = None, *, clock: Callable[[], float] = time.monotonic) -> None:
        """
        Initialize the LicensePlateExtension.

        Args:
            backend: The backend to use for plate detection.
            clock: The clock to use for timing.

        Returns:
            None
        """
        self.context: ExtensionContext | None = None
        self.backend = backend
        self._clock = clock
        self._last_seen: dict[tuple[str, str], float] = {}
        self._cooldown = 2.0
        self._min_ocr_confidence = 0.0
        self._detect_every_n_frames = 1
        self._processed_frames: dict[str, int] = {}
        self._process_fps = 1.0
        self._last_detection_at: dict[str, float] = {}
        self._plate_validation_pattern = ""
        self._pattern_cache: dict[str, re.Pattern[str] | None] = {}

    def initialize(self, context: ExtensionContext) -> None:
        """
        Initialize the LicensePlateExtension.

        Args:
            context: The context to use for initialization.

        Returns:
            None
        """
        self.context = context
        settings = dict(context.config)
        self._cooldown = max(0.0, float(settings.get("duplicate_cooldown", 3.0)))
        self._min_ocr_confidence = min(1.0, max(0.0, float(settings.get("min_ocr_confidence", 0.25))))
        self._detect_every_n_frames = max(1, min(30, int(settings.get("detect_every_n_frames", 1))))
        self._process_fps = max(1.0, min(30.0, float(settings.get("process_fps", 1))))
        self._plate_validation_pattern = str(settings.get("plate_validation_pattern") or "").strip()
        self._pattern_cache.clear()

        if self.backend is None:
            self.backend = FastALPRBackend(
                detector_model=str(settings.get("detector_model") or "yolo-v9-t-384-license-plate-end2end"),
                ocr_model=str(settings.get("ocr_model") or "cct-s-v2-global-model"),
                device=str(settings.get("device") or "cpu"),
                confidence=float(settings.get("min_confidence", 0.25)),
            )

    def run(self, stop_event: Any, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Run the LicensePlateExtension.

        Args:
            stop_event: The event to use for stopping the extension.
            emit: The function to use for emitting messages.

        Returns:
            None
        """
        if self.context is None:
            raise RuntimeError("Extension must be initialized before run()")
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

    def _compiled_pattern(self, pattern: str) -> re.Pattern[str] | None:
        """
        Compile a plate validation pattern, caching the result.

        An empty or invalid pattern disables validation.

        Args:
            pattern: The raw pattern string.

        Returns:
            The compiled regex, or None when validation is disabled.
        """
        pattern = str(pattern or "").strip()
        if not pattern:
            return None
        if pattern not in self._pattern_cache:
            try:
                self._pattern_cache[pattern] = re.compile(pattern)
            except re.error as exc:
                logger.warning("Invalid plate validation pattern %r: %s", pattern, exc)
                self._pattern_cache[pattern] = None
        return self._pattern_cache[pattern]

    def process_packet(self, packet: FramePacket, emit: Callable[[dict[str, Any]], None]) -> int:
        """
        Process a packet of frames.

        Args:
            packet: The packet of frames to process.
            emit: The function to use for emitting messages.

        Returns:
            The number of plates recognized.
        """
        if self.context is None or self.backend is None:
            raise RuntimeError("FastALPR backend is not initialized")

        camera_settings = self.context.camera_settings.get(packet.camera_id, {})
        if not camera_settings.get("enabled", False):
            return 0

        frame = packet.frame
        if not isinstance(frame, np.ndarray) or frame.ndim < 2 or frame.size == 0:
            return 0

        frame_number = self._processed_frames.get(packet.camera_id, 0) + 1
        self._processed_frames[packet.camera_id] = frame_number
        detect_every_n_frames = max(
            1,
            min(300, int(camera_settings.get("detect_every_n_frames", self._detect_every_n_frames)))
        )
        if (frame_number - 1) % detect_every_n_frames:
            return 0

        height, width = frame.shape[:2]
        min_width = max(1, int(camera_settings.get("min_plate_width", 80)))
        camera_pattern = str(camera_settings.get("plate_validation_pattern") or "").strip()
        validation_regex = self._compiled_pattern(camera_pattern or self._plate_validation_pattern)
        try:
            normalized_zone = parse_normalized_zone(camera_settings.get("recognition_zone"))
        except ZoneValidationError:
            normalized_zone = []
        zone_points = normalized_zone_to_pixels(normalized_zone, width, height)
        crop_box = normalized_zone_to_crop_box(normalized_zone, width, height)
        emitted = 0

        process_fps = max(1.0, min(30.0, float(camera_settings.get("process_fps", self._process_fps))))
        now = self._clock()
        interval = 1.0 / process_fps
        last_detection = self._last_detection_at.get(packet.camera_id)
        if last_detection is not None and now - last_detection < interval:
            return 0
        self._last_detection_at[packet.camera_id] = now

        crop_left = 0
        crop_top = 0
        detection_frame = frame
        if crop_box is not None:
            crop_left, crop_top, crop_right, crop_bottom = crop_box
            if crop_right <= crop_left or crop_bottom <= crop_top:
                return 0
            if crop_left != 0 or crop_top != 0 or crop_right != width or crop_bottom != height:
                detection_frame = np.ascontiguousarray(
                    frame[crop_top:crop_bottom, crop_left:crop_right]
                )

        for result in self.backend.detect(detection_frame):
            x1, y1, x2, y2 = result["bbox"]
            left = max(0, min(width, int(x1) + crop_left))
            top = max(0, min(height, int(y1) + crop_top))
            right = max(0, min(width, int(x2) + crop_left))
            bottom = max(0, min(height, int(y2) + crop_top))
            if right <= left or bottom <= top or right - left < min_width:
                continue
            if zone_points is not None:
                center_x = (left + right) / 2.0
                center_y = (top + bottom) / 2.0
                if not point_in_polygon(center_x, center_y, zone_points):
                    continue

            plate = normalize_plate_text(result.get("text", ""))
            ocr_confidence = float(result.get("ocr_confidence", 0.0))
            detector_confidence = float(result.get("detector_confidence", 0.0))
            if len(plate) < 4 or ocr_confidence < self._min_ocr_confidence:
                continue
            if validation_regex is not None and validation_regex.fullmatch(plate) is None:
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
                # values explicitly whitelisted by the extension manifest.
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
        """
        Shutdown the LicensePlateExtension.

        Returns:
            None
        """
        close = getattr(self.backend, "close", None)
        if callable(close):
            close()
