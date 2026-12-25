# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Aggregate FPS, latency percentiles, and detection quality metrics sent to telemetry."""

from __future__ import annotations

from collections import deque
import time
from typing import Optional

from system.core.counter_config import CounterSettings
from system.utils.telemetry import get_telemetry


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (pct / 100.0) * (len(sorted_values) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = idx - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


class PerfReporter:
    """
    Accumulates per-frame timings and quality counters, reporting them as one
    ``stream_performance`` telemetry event per window with p50/p95/max latencies.
    """

    REPORT_INTERVAL: float = 300.0
    MIN_FRAMES: int = 20
    MIN_FORCED_FRAMES: int = 5
    SAMPLE_CAP: int = 300

    def __init__(self, settings: CounterSettings) -> None:
        self.settings = settings
        self.frame_count: int = 0
        self.total_frame_time: float = 0.0
        self.total_inference_time: float = 0.0
        self.empty_frames: int = 0
        self.counted_objects: int = 0
        self.reid_matches: int = 0
        self._inf_samples_ms: deque[float] = deque(maxlen=self.SAMPLE_CAP)
        self._frame_samples_ms: deque[float] = deque(maxlen=self.SAMPLE_CAP)
        self._last_report_time: float = time.monotonic()

    def note_frame(
        self,
        frame_seconds: float,
        inference_seconds: float,
        *,
        had_detections: Optional[bool] = None,
        counted_delta: int = 0,
        reid_delta: int = 0,
    ) -> None:
        """Add one processed frame to the current window and close the window if due."""
        self.frame_count += 1
        self.total_inference_time += inference_seconds
        self.total_frame_time += frame_seconds
        self._inf_samples_ms.append(inference_seconds * 1000.0)
        self._frame_samples_ms.append(frame_seconds * 1000.0)
        if had_detections is False:
            self.empty_frames += 1
        if counted_delta > 0:
            self.counted_objects += int(counted_delta)
        if reid_delta > 0:
            self.reid_matches += int(reid_delta)
        self.maybe_report()

    def maybe_report(self, force: bool = False) -> None:
        """Emit aggregate FPS, latency percentiles, and quality metrics if due."""
        now = time.monotonic()
        elapsed = now - self._last_report_time
        if (elapsed >= self.REPORT_INTERVAL and self.frame_count >= self.MIN_FRAMES) or (
            force and self.frame_count >= self.MIN_FORCED_FRAMES
        ):
            avg_fps = self.frame_count / max(0.001, elapsed)
            avg_inf_ms = (self.total_inference_time / max(1, self.frame_count)) * 1000.0
            avg_frame_ms = (self.total_frame_time / max(1, self.frame_count)) * 1000.0

            inf_sorted = sorted(self._inf_samples_ms)
            frame_sorted = sorted(self._frame_samples_ms)
            device = str(getattr(self.settings, 'device', '') or '')
            imgsz = getattr(self.settings, 'imgsz', None) or getattr(self.settings, 'img_size', None)

            props: dict[str, object] = {
                'location': self.settings.location,
                'model_type': str(self.settings.model_type),
                'backend': str(self.settings.backend),
                'fps': round(avg_fps, 1),
                'inference_ms': round(avg_inf_ms, 1),
                'inf_p50_ms': round(_percentile(inf_sorted, 50), 1),
                'inf_p95_ms': round(_percentile(inf_sorted, 95), 1),
                'inf_max_ms': round(inf_sorted[-1], 1) if inf_sorted else 0.0,
                'frame_ms': round(avg_frame_ms, 1),
                'frame_p95_ms': round(_percentile(frame_sorted, 95), 1),
                'frames_count': self.frame_count,
                'counted_objects': self.counted_objects,
                'reid_matches': self.reid_matches,
                'empty_frame_ratio': round(self.empty_frames / max(1, self.frame_count), 3),
            }
            if device:
                props['device'] = device
            if isinstance(imgsz, (int, float)) and imgsz > 0:
                props['imgsz'] = int(imgsz)

            get_telemetry().track('stream_performance', props)
            self.frame_count = 0
            self.total_frame_time = 0.0
            self.total_inference_time = 0.0
            self.empty_frames = 0
            self.counted_objects = 0
            self.reid_matches = 0
            self._inf_samples_ms.clear()
            self._frame_samples_ms.clear()
            self._last_report_time = now
