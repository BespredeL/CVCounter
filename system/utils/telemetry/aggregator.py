# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Thread-safe in-memory aggregation for errors, feature usage, and stream health."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Optional

from .constants import _utc_now_iso


class TelemetryAggregator:
    """
    Folds repetitive telemetry signals into compact, high-signal summaries:

    - Errors: first occurrence in a window emits immediately with ``count=1``;
      subsequent duplicates increment ``count`` and update ``last_ts`` so a flush
      reports the true frequency instead of silently discarding repeats.
    - Feature usage: view/action events accumulate into ``feature_usage_summary``.
    - Stream health: camera disconnects/reconnects accumulate per location into
      ``stream_health_window`` with counts and accumulated downtime.
    """

    def __init__(self, max_error_buckets: int = 500) -> None:
        self._lock = threading.Lock()
        self._max_error_buckets = max_error_buckets
        self._error_buckets: dict[str, dict[str, Any]] = {}
        self._feature_counts: dict[str, int] = {}
        self._stream_health: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Error aggregation
    # ------------------------------------------------------------------

    def record_error(
        self,
        fingerprint: str,
        template_event: dict[str, Any],
        window_sec: float,
    ) -> bool:
        """
        Register an error occurrence.

        Returns True when the caller should emit this occurrence immediately
        (first occurrence in the current window). Subsequent occurrences inside
        ``window_sec`` are aggregated and drained on the next flush.
        """
        now_mono = time.monotonic()
        now_iso = template_event.get('ts') or _utc_now_iso()
        with self._lock:
            bucket = self._error_buckets.get(fingerprint)
            if bucket is None or (now_mono - bucket['window_start_mono']) >= window_sec:
                if len(self._error_buckets) >= self._max_error_buckets:
                    self._evict_oldest_error_bucket()
                self._error_buckets[fingerprint] = {
                    'window_start_mono': now_mono,
                    'first_ts': now_iso,
                    'last_ts': now_iso,
                    'pending_count': 0,  # first occurrence is emitted right away
                    'emitted_initial': True,
                    'template': dict(template_event),
                }
                return True

            bucket['pending_count'] += 1
            bucket['last_ts'] = now_iso
            return False

    def drain_error_updates(self) -> list[dict[str, Any]]:
        """Return summary events for errors that repeated since their initial emission."""
        updates: list[dict[str, Any]] = []
        with self._lock:
            for fingerprint, bucket in list(self._error_buckets.items()):
                count = int(bucket.get('pending_count') or 0)
                if count <= 0:
                    continue
                template = dict(bucket['template'])
                err = dict(template.get('error') or {})
                err['fingerprint'] = fingerprint
                err['count'] = count
                err['first_ts'] = bucket['first_ts']
                err['last_ts'] = bucket['last_ts']
                props = dict(template.get('props') or {})
                props['aggregated'] = True
                updates.append({
                    'id': str(uuid.uuid4()),
                    'ts': bucket['last_ts'],
                    'type': 'error',
                    'name': template.get('name') or 'uncaught_exception',
                    'props': props,
                    'error': err,
                })
                bucket['pending_count'] = 0
                bucket['first_ts'] = bucket['last_ts']
        return updates

    def _evict_oldest_error_bucket(self) -> None:
        if not self._error_buckets:
            return
        oldest_key = min(
            self._error_buckets,
            key=lambda k: self._error_buckets[k]['window_start_mono'],
        )
        self._error_buckets.pop(oldest_key, None)

    # ------------------------------------------------------------------
    # Feature usage counters
    # ------------------------------------------------------------------

    def increment_feature(self, name: str, amount: int = 1) -> None:
        """Increment a usage counter for ``feature_usage_summary``."""
        key = str(name or '').strip()
        if not key or amount <= 0:
            return
        with self._lock:
            self._feature_counts[key] = self._feature_counts.get(key, 0) + int(amount)

    def drain_feature_summary(self) -> Optional[dict[str, Any]]:
        """Return a ``feature_usage_summary`` event if any counters are non-zero."""
        with self._lock:
            if not self._feature_counts:
                return None
            counts = dict(self._feature_counts)
            self._feature_counts.clear()
        return {
            'id': str(uuid.uuid4()),
            'ts': _utc_now_iso(),
            'type': 'usage',
            'name': 'feature_usage_summary',
            'props': {
                'counters': counts,
                'total': sum(counts.values()),
            },
        }

    # ------------------------------------------------------------------
    # Stream health windows
    # ------------------------------------------------------------------

    def record_stream_event(
        self,
        location: str,
        event_name: str,
        reason: str = '',
    ) -> None:
        """Accumulate disconnect/reconnect counts and downtime per location."""
        loc = str(location or '').strip() or 'unknown'
        now_mono = time.monotonic()
        with self._lock:
            state = self._stream_health.get(loc)
            if state is None:
                state = {
                    'lost_count': 0,
                    'reconnect_count': 0,
                    'reconnect_failures': 0,
                    'downtime_sec': 0.0,
                    'lost_since_mono': None,
                    'last_reason': '',
                }
                self._stream_health[loc] = state

            if event_name == 'stream_lost':
                state['lost_count'] += 1
                if reason:
                    state['last_reason'] = str(reason)[:64]
                if reason == 'reconnect_limit':
                    state['reconnect_failures'] += 1
                if state['lost_since_mono'] is None:
                    state['lost_since_mono'] = now_mono
            elif event_name == 'stream_reconnected':
                state['reconnect_count'] += 1
                lost_since = state.get('lost_since_mono')
                if lost_since is not None:
                    state['downtime_sec'] += max(0.0, now_mono - lost_since)
                    state['lost_since_mono'] = None

    def drain_stream_health(self) -> list[dict[str, Any]]:
        """Return one ``stream_health_window`` event per active camera with issues."""
        now_mono = time.monotonic()
        now_iso = _utc_now_iso()
        events: list[dict[str, Any]] = []
        with self._lock:
            for loc, state in list(self._stream_health.items()):
                downtime = float(state['downtime_sec'])
                lost_since = state.get('lost_since_mono')
                if lost_since is not None:
                    downtime += max(0.0, now_mono - lost_since)
                events.append({
                    'id': str(uuid.uuid4()),
                    'ts': now_iso,
                    'type': 'usage',
                    'name': 'stream_health_window',
                    'props': {
                        'location': loc,
                        'lost_count': int(state['lost_count']),
                        'reconnect_count': int(state['reconnect_count']),
                        'reconnect_failures': int(state['reconnect_failures']),
                        'downtime_sec': round(downtime, 1),
                        'last_reason': state['last_reason'],
                    },
                })
            self._stream_health.clear()
        return events

    def drain_all(self) -> list[dict[str, Any]]:
        """Drain all pending aggregated events."""
        items: list[dict[str, Any]] = []
        items.extend(self.drain_error_updates())
        feature = self.drain_feature_summary()
        if feature is not None:
            items.append(feature)
        items.extend(self.drain_stream_health())
        return items

    def clear(self) -> None:
        """Reset all in-memory aggregation state."""
        with self._lock:
            self._error_buckets.clear()
            self._feature_counts.clear()
            self._stream_health.clear()
