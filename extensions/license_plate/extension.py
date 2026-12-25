# -*- coding: utf-8 -*-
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
from collections import deque
from collections.abc import Callable, Mapping
import hashlib
from typing import Any

import numpy as np

from extensions.license_plate.backends import FastALPRBackend
from system.extensions.contracts import (
    FramePacket,
    ExtensionContext,
    SharedFrameRef,
    ack_frame_packet,
    attach_frame_packet,
)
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
        self._max_cooldown = 2.0
        self._min_ocr_confidence = 0.0
        self._detect_every_n_frames = 1
        self._processed_frames: dict[str, int] = {}
        self._process_fps = 1.0
        self._last_detection_at: dict[str, float] = {}
        self._camera_avg_ms: dict[str, float] = {}
        self._camera_processed: dict[str, int] = {}
        self._camera_skipped_stale: dict[str, int] = {}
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
        self._max_cooldown = self._cooldown
        self._min_ocr_confidence = min(1.0, max(0.0, float(settings.get("min_ocr_confidence", 0.25))))
        self._detect_every_n_frames = max(1, min(300, int(settings.get("detect_every_n_frames", 1))))
        self._process_fps = max(1.0, min(30.0, float(settings.get("process_fps", 1))))
        self._plate_validation_pattern = str(settings.get("plate_validation_pattern") or "").strip()
        self._pattern_cache.clear()
        self._fallback_targets = {}
        self._source_settings = {}
        self._external_streams = {}
        self._last_detection_at.clear()
        self._camera_avg_ms.clear()
        self._camera_processed.clear()
        self._camera_skipped_stale.clear()
        with self._external_lock:
            self._external_latest.clear()

        url_to_source_key: dict[str, str] = {}
        for camera_id, raw_values in context.camera_settings.items():
            if not isinstance(raw_values, Mapping) or not raw_values.get("enabled", False):
                continue
            main_id = str(camera_id)
            cam_cooldown = raw_values.get("duplicate_cooldown")
            if cam_cooldown is not None:
                try:
                    self._max_cooldown = max(self._max_cooldown, float(cam_cooldown))
                except (TypeError, ValueError):
                    pass
            fallback = str(raw_values.get("fallback_camera") or "").strip()
            if not fallback or fallback == main_id:
                continue
            if fallback in context.camera_settings:
                self._fallback_targets.setdefault(fallback, []).append(main_id)
            else:
                # Anything that is not a configured camera ID is treated as
                # an external stream URL, file path, or device index.
                # Deduplicate identical stream sources so multiple cameras do
                # not open duplicate VideoCapture readers.
                normalized_source = fallback.strip()
                source_key = url_to_source_key.get(normalized_source)
                if source_key is None:
                    digest = hashlib.sha1(normalized_source.encode("utf-8")).hexdigest()[:10]
                    source_key = f"{_EXTERNAL_SOURCE_PREFIX}{digest}"
                    url_to_source_key[normalized_source] = source_key
                    self._external_streams[source_key] = normalized_source
                    self._source_settings[source_key] = dict(raw_values)
                else:
                    # Shared external stream: use the highest process_fps required by any camera.
                    existing_cfg = self._source_settings.get(source_key, {})
                    try:
                        existing_fps = float(existing_cfg.get("process_fps", self._process_fps))
                    except (TypeError, ValueError):
                        existing_fps = self._process_fps
                    try:
                        candidate_fps = float(raw_values.get("process_fps", self._process_fps))
                    except (TypeError, ValueError):
                        candidate_fps = self._process_fps
                    if candidate_fps > existing_fps:
                        existing_cfg["process_fps"] = candidate_fps
                self._fallback_targets.setdefault(source_key, []).append(main_id)
        for targets in self._fallback_targets.values():
            targets.sort()

        if self.backend is None:
            self.backend = FastALPRBackend(
                detector_model=str(settings.get("detector_model") or "yolo-v9-t-384-license-plate-end2end"),
                ocr_model=str(settings.get("ocr_model") or "cct-s-v2-global-model"),
                device=str(settings.get("device") or "cpu"),
                confidence=float(settings.get("min_confidence", 0.25)),
            )

    def _camera_process_fps(self, source_camera_id: str) -> float:
        """
        Resolve effective process_fps for one source camera.

        Args:
            source_camera_id: Identifier of the source camera.

        Returns:
            Effective processing rate in frames per second.
        """
        if self.context is None:
            return self._process_fps
        settings = self._source_settings.get(source_camera_id)
        if not isinstance(settings, Mapping):
            settings = self.context.camera_settings.get(source_camera_id, {})
        if isinstance(settings, Mapping) and settings.get("process_fps") is not None:
            try:
                return max(1.0, min(30.0, float(settings.get("process_fps"))))
            except (TypeError, ValueError):
                pass
        return self._process_fps

    def _camera_cooldown(self, camera_id: str) -> float:
        """
        Resolve duplicate suppression interval for one target camera.

        Args:
            camera_id: Identifier of the target camera.

        Returns:
            Duplicate suppression cooldown in seconds.
        """
        if self.context is None:
            return self._cooldown
        settings = self.context.camera_settings.get(camera_id, {})
        if isinstance(settings, Mapping) and settings.get("duplicate_cooldown") is not None:
            try:
                return max(0.0, float(settings.get("duplicate_cooldown")))
            except (TypeError, ValueError):
                pass
        return self._cooldown

    def _drain_pending_packets(
            self,
            pending: dict[str, FramePacket],
            rr_order: deque[str],
            last_external_sequence: dict[str, int],
    ) -> None:
        """
        Non-blockingly drain broker and external frames, keeping latest per camera.

        Args:
            pending: Mapping of camera ID to the latest queued frame packet.
            rr_order: Round-robin queue of camera identifiers.
            last_external_sequence: Last processed sequence number per external source.

        Returns:
            None
        """
        if self.context is not None and self.context.frames is not None:
            while True:
                try:
                    packet = self.context.frames.get_nowait()
                except queue.Empty:
                    break
                if packet is None:
                    continue
                cam_id = str(packet.camera_id)
                previous = pending.get(cam_id)
                if previous is not None:
                    ack_frame_packet(previous)
                pending[cam_id] = packet
                if cam_id not in rr_order:
                    rr_order.append(cam_id)

        if self._external_streams:
            for source_key in list(self._external_streams):
                with self._external_lock:
                    latest = self._external_latest.get(source_key)
                if latest is None:
                    continue
                sequence, timestamp, frame = latest
                if sequence <= last_external_sequence.get(source_key, 0):
                    continue
                last_external_sequence[source_key] = sequence
                pending[source_key] = FramePacket(
                    camera_id=source_key,
                    sequence=sequence,
                    timestamp=timestamp,
                    frame=frame,
                    frame_type="fallback",
                )
                if source_key not in rr_order:
                    rr_order.append(source_key)

    def _release_stale_shm_packets(
            self,
            pending: dict[str, FramePacket],
            now: float,
    ) -> None:
        """
        Release unacked SharedFrameRef packets for cameras that are not due yet.

        Holding an unacked SharedFrameRef in ``pending`` marks the camera busy
        in FrameBroker and blocks delivery of fresher frames until the timer
        expires. Releasing it early lets the broker supply the newest frame
        when the camera's turn actually arrives.

        Args:
            pending: Mapping of camera ID to the latest queued frame packet.
            now: Current monotonic timestamp in seconds.

        Returns:
            None
        """
        for cam_id, packet in list(pending.items()):
            if not isinstance(packet.frame, SharedFrameRef):
                continue
            last_at = self._last_detection_at.get(cam_id)
            if last_at is None:
                continue
            interval = 1.0 / self._camera_process_fps(cam_id)
            remaining = interval - (now - last_at)
            if remaining > 0.05:
                ack_frame_packet(packet)
                pending.pop(cam_id, None)
                self._camera_skipped_stale[cam_id] = self._camera_skipped_stale.get(cam_id, 0) + 1

    def _select_next_packet(
            self,
            pending: dict[str, FramePacket],
            rr_order: deque[str],
            now: float,
    ) -> tuple[FramePacket | None, float]:
        """
        Pick the most overdue ready packet using normalized weighted round-robin.

        Priority is ``(now - last_at) / interval`` (``inf`` for never-seen
        cameras), with ties broken by round-robin position. This prevents
        starvation and preserves configured FPS ratios under overload in a
        single worker process.

        Args:
            pending: Mapping of camera ID to the latest queued frame packet.
            rr_order: Round-robin queue of camera identifiers.
            now: Current monotonic timestamp in seconds.

        Returns:
            Tuple of ``(packet, sleep_hint_seconds)``.
        """
        if not pending:
            return None, 0.05 if self._external_streams else 0.25

        self._release_stale_shm_packets(pending, now)
        if not pending:
            return None, 0.05 if self._external_streams else 0.25

        nearest_wait = 0.05 if self._external_streams else 0.25
        best_cam_id: str | None = None
        best_ratio: float = -1.0

        for cam_id in list(rr_order):
            packet = pending.get(cam_id)
            if packet is None:
                continue
            interval = 1.0 / self._camera_process_fps(cam_id)
            last_at = self._last_detection_at.get(cam_id)
            if last_at is None:
                ratio = float("inf")
            else:
                elapsed = now - last_at
                if elapsed < interval:
                    remaining = interval - elapsed
                    if remaining < nearest_wait:
                        nearest_wait = max(0.005, remaining)
                    continue
                ratio = elapsed / interval
            if ratio > best_ratio:
                best_ratio = ratio
                best_cam_id = cam_id

        if best_cam_id is not None:
            try:
                rr_order.remove(best_cam_id)
            except ValueError:
                pass
            rr_order.append(best_cam_id)
            return pending.pop(best_cam_id, None), 0.0

        return None, nearest_wait

    def run(self, stop_event: Any, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Run the LicensePlateExtension with fair round-robin camera scheduling.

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
        pending: dict[str, FramePacket] = {}
        rr_order: deque[str] = deque()
        try:
            while not stop_event.is_set():
                self._drain_pending_packets(pending, rr_order, last_external_sequence)
                now = self._clock()
                packet, wait_seconds = self._select_next_packet(pending, rr_order, now)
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
                    continue

                if not pending:
                    try:
                        incoming = self.context.frames.get(timeout=wait_seconds)
                    except queue.Empty:
                        continue
                    if incoming is not None:
                        cam_id = str(incoming.camera_id)
                        previous = pending.get(cam_id)
                        if previous is not None:
                            ack_frame_packet(previous)
                        pending[cam_id] = incoming
                        if cam_id not in rr_order:
                            rr_order.append(cam_id)
                else:
                    stop_event.wait(min(wait_seconds, 0.05))
        finally:
            for leftover in pending.values():
                ack_frame_packet(leftover)
            pending.clear()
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
            ack_frame_packet(packet)
            return 0

        # Check FPS pacing BEFORE advancing detect_every_n_frames so dropped
        # frames do not consume frame-stride slots.
        process_fps = self._camera_process_fps(source_camera_id)
        now = self._clock()
        interval = 1.0 / process_fps
        last_detection = self._last_detection_at.get(source_camera_id)
        if last_detection is not None and now - last_detection < interval:
            ack_frame_packet(packet)
            return 0

        frame_number = self._processed_frames.get(source_camera_id, 0) + 1
        self._processed_frames[source_camera_id] = frame_number
        detect_every_n_frames = max(
            1,
            min(300, int(camera_settings.get("detect_every_n_frames", self._detect_every_n_frames)))
        )
        if (frame_number - 1) % detect_every_n_frames:
            ack_frame_packet(packet)
            return 0

        started_at = self._clock()
        frame, close_frame = attach_frame_packet(packet)
        try:
            if not isinstance(frame, np.ndarray) or frame.ndim < 2 or frame.size == 0:
                return 0

            height, width = frame.shape[:2]
            # Geometry settings (zone and minimum plate width) belong to the
            # physical source camera (including a secondary fallback_camera).
            min_width = max(1, int(camera_settings.get("min_plate_width", 80)))
            try:
                normalized_zone = parse_normalized_zone(camera_settings.get("recognition_zone"))
            except ZoneValidationError:
                normalized_zone = []
            zone_points = normalized_zone_to_pixels(normalized_zone, width, height)
            crop_box = normalized_zone_to_crop_box(normalized_zone, width, height)
            emitted = 0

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

                now = self._clock()
                for target_camera_id in target_cameras:
                    target_settings = self.context.camera_settings.get(target_camera_id, {})
                    if not isinstance(target_settings, Mapping):
                        target_settings = {}
                    # Event validation & duplicate suppression are scoped to each target camera.
                    target_pattern = str(
                        target_settings.get("plate_validation_pattern") or ""
                    ).strip() or str(
                        camera_settings.get("plate_validation_pattern") or ""
                    ).strip() or self._plate_validation_pattern
                    validation_regex = self._compiled_pattern(target_pattern)
                    if validation_regex is not None and validation_regex.fullmatch(plate) is None:
                        continue

                    cooldown = self._camera_cooldown(target_camera_id)
                    identity = (target_camera_id, plate)
                    previous = self._last_seen.get(identity)
                    if previous is not None and now - previous < cooldown:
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
                cutoff = self._clock() - max(self._max_cooldown, 60.0)
                self._last_seen = {
                    key: seen_at for key, seen_at in self._last_seen.items()
                    if seen_at >= cutoff
                }
            return emitted
        finally:
            self._last_detection_at[source_camera_id] = started_at
            elapsed_ms = max(0.0, (self._clock() - started_at) * 1000.0)
            prev_avg = self._camera_avg_ms.get(source_camera_id)
            self._camera_avg_ms[source_camera_id] = (
                elapsed_ms if prev_avg is None else (prev_avg * 0.8 + elapsed_ms * 0.2)
            )
            self._camera_processed[source_camera_id] = self._camera_processed.get(source_camera_id, 0) + 1
            close_frame()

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
