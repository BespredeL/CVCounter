# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Process-isolated FastALPR extension for CVCounter."""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from collections.abc import Callable, Mapping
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

_EXTERNAL_SOURCE_PREFIX = "__stream__:"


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
        self._fallback_targets: dict[str, list[str]] = {}
        self._source_settings: dict[str, dict[str, Any]] = {}
        self._external_streams: dict[str, str] = {}
        self._external_latest: dict[str, tuple[int, float, np.ndarray]] = {}
        self._external_lock = threading.Lock()
        self._external_stop = threading.Event()
        self._external_threads: list[threading.Thread] = []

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
        self._fallback_targets = {}
        self._source_settings = {}
        self._external_streams = {}
        with self._external_lock:
            self._external_latest.clear()
        for camera_id, raw_values in context.camera_settings.items():
            if not isinstance(raw_values, Mapping) or not raw_values.get("enabled", False):
                continue
            main_id = str(camera_id)
            fallback = str(raw_values.get("fallback_camera") or "").strip()
            if not fallback or fallback == main_id:
                continue
            if fallback in context.camera_settings:
                self._fallback_targets.setdefault(fallback, []).append(main_id)
            else:
                # Anything that is not a configured camera ID is treated as
                # an external stream URL, file path, or device index.
                source_key = f"{_EXTERNAL_SOURCE_PREFIX}{main_id}"
                self._fallback_targets.setdefault(source_key, []).append(main_id)
                self._external_streams[source_key] = fallback
                self._source_settings[source_key] = dict(raw_values)
        for targets in self._fallback_targets.values():
            targets.sort()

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

        self._start_external_streams(emit)
        last_external_sequence: dict[str, int] = {}
        timeout = 0.05 if self._external_streams else 0.25
        try:
            while not stop_event.is_set():
                try:
                    packet = self.context.frames.get(timeout=timeout)
                except queue.Empty:
                    packet = None
                if packet is not None:
                    try:
                        self.process_packet(packet, emit)
                    except Exception as exc:
                        emit({
                            "type": "processing_error",
                            "camera_id": getattr(packet, "camera_id", None),
                            "sequence": getattr(packet, "sequence", None),
                            "error": f"{type(exc).__name__}: {exc}",
                        })

                if not self._external_streams:
                    continue
                for source_key in list(self._external_streams):
                    with self._external_lock:
                        latest = self._external_latest.get(source_key)
                    if latest is None:
                        continue
                    sequence, timestamp, frame = latest
                    if sequence <= last_external_sequence.get(source_key, 0):
                        continue
                    last_external_sequence[source_key] = sequence
                    external_packet = FramePacket(
                        camera_id=source_key,
                        sequence=sequence,
                        timestamp=timestamp,
                        frame=frame,
                        frame_type="fallback",
                    )
                    try:
                        self.process_packet(external_packet, emit)
                    except Exception as exc:
                        emit({
                            "type": "processing_error",
                            "camera_id": source_key,
                            "sequence": sequence,
                            "error": f"{type(exc).__name__}: {exc}",
                        })
        finally:
            self._stop_external_streams()

    def _start_external_streams(self, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Start background readers for external fallback camera sources.

        Args:
            emit: Event callback passed to the extension worker.

        Returns:
            None
        """
        if not self._external_streams:
            return
        self._external_stop = threading.Event()
        self._external_threads = []
        for source_key, source in list(self._external_streams.items()):
            thread = threading.Thread(
                target=self._external_stream_loop,
                args=(source_key, source, self._external_stop, emit),
                name=f"license-plate-stream-{source_key}",
                daemon=True,
            )
            thread.start()
            self._external_threads.append(thread)

    def _stop_external_streams(self) -> None:
        """
        Stop external stream readers and wait briefly for them to finish.

        Returns:
            None
        """
        self._external_stop.set()
        for thread in list(self._external_threads):
            if thread.is_alive():
                thread.join(timeout=1.0)
        self._external_threads = []

    def _external_stream_loop(
            self,
            source_key: str,
            source: str,
            stop_event: threading.Event,
            emit: Callable[[dict[str, Any]], None],
    ) -> None:
        """
        Read one external fallback stream and keep its latest frame available.

        Args:
            source_key: Internal source key used for frame attribution.
            source: Stream URL, file path, or device index.
            stop_event: Event that stops the reader.
            emit: Event callback passed to the extension worker.

        Returns:
            None
        """
        try:
            import cv2
        except Exception as exc:
            emit({
                "type": "fallback_stream_error",
                "camera_id": source_key,
                "error": f"OpenCV is unavailable: {type(exc).__name__}: {exc}",
            })
            return

        target_cameras = self._fallback_targets.get(source_key) or [source_key]
        target_camera = target_cameras[0]
        sequence = 0
        connected = False
        error_reported = False
        while not stop_event.is_set():
            capture = None
            try:
                capture = (
                    cv2.VideoCapture(int(source))
                    if source.isdigit()
                    else cv2.VideoCapture(source)
                )
                if not capture.isOpened():
                    raise RuntimeError(f"Cannot open fallback stream: {source}")
                if not connected:
                    connected = True
                    error_reported = False
                    emit({
                        "type": "fallback_stream_connected",
                        "camera_id": target_camera,
                        "source_camera_id": source_key,
                    })
                while not stop_event.is_set():
                    ok, frame = capture.read()
                    if not ok or not isinstance(frame, np.ndarray) or frame.size == 0:
                        break
                    sequence += 1
                    with self._external_lock:
                        self._external_latest[source_key] = (sequence, time.time(), frame)
            except Exception as exc:
                connected = False
                if not error_reported and not stop_event.is_set():
                    error_reported = True
                    emit({
                        "type": "fallback_stream_error",
                        "camera_id": target_camera,
                        "source_camera_id": source_key,
                        "error": f"{type(exc).__name__}: {exc}",
                    })
            finally:
                if capture is not None:
                    try:
                        capture.release()
                    except Exception:
                        pass
            if not stop_event.is_set():
                stop_event.wait(2.0)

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

        source_camera_id = str(packet.camera_id)
        registered_settings = self.context.camera_settings.get(source_camera_id, {})
        if not isinstance(registered_settings, Mapping):
            registered_settings = {}
        camera_settings = self._source_settings.get(source_camera_id, registered_settings)
        if not isinstance(camera_settings, Mapping):
            camera_settings = {}
        target_cameras: list[str] = []
        if registered_settings.get("enabled", False):
            target_cameras.append(source_camera_id)
        for target_camera_id in self._fallback_targets.get(source_camera_id, []):
            if target_camera_id != source_camera_id and target_camera_id not in target_cameras:
                target_cameras.append(target_camera_id)
        if not target_cameras:
            return 0

        frame = packet.frame
        if not isinstance(frame, np.ndarray) or frame.ndim < 2 or frame.size == 0:
            return 0

        frame_number = self._processed_frames.get(source_camera_id, 0) + 1
        self._processed_frames[source_camera_id] = frame_number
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
        last_detection = self._last_detection_at.get(source_camera_id)
        if last_detection is not None and now - last_detection < interval:
            return 0
        self._last_detection_at[source_camera_id] = now

        crop_left = 0
        crop_top = 0
        detection_frame = frame
        if crop_box is not None:
            crop_left, crop_top, crop_right, crop_bottom = crop_box
            if crop_right <= crop_left or crop_bottom <= crop_top:
                return 0
            if crop_left != 0 or crop_top != 0 or crop_right != width or crop_bottom != height:
                detection_frame = np.ascontiguousarray(frame[crop_top:crop_bottom, crop_left:crop_right])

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
            for target_camera_id in target_cameras:
                identity = (target_camera_id, plate)
                previous = self._last_seen.get(identity)
                if previous is not None and now - previous < self._cooldown:
                    continue
                self._last_seen[identity] = now

                event: dict[str, Any] = {
                    "type": "license_plate_recognized",
                    "camera_id": target_camera_id,
                    "sequence": int(packet.sequence),
                    "timestamp": float(packet.timestamp),
                    "plate": plate,
                    "detector_confidence": detector_confidence,
                    "ocr_confidence": ocr_confidence,
                    "bbox": [left, top, right, bottom],
                    # Generic counter-field update contract. The core only applies
                    # values explicitly whitelisted by the extension manifest.
                    "field_values": {"plate": plate},
                }
                if target_camera_id != source_camera_id:
                    event["source_camera_id"] = source_camera_id
                    event["fallback"] = True
                emit(event)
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
        self._external_stop.set()

    def shutdown(self) -> None:
        """
        Shutdown the LicensePlateExtension.

        Returns:
            None
        """
        self._stop_external_streams()
        close = getattr(self.backend, "close", None)
        if callable(close):
            close()
