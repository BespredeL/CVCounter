# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from __future__ import annotations

import os
import re
import sys
import threading
import time
import traceback
import uuid
from typing import Any, Optional

from system.__version__ import APP_VERSION
from system.utils.paths import resolve_project_path
from system.utils.telemetry_sanitize import (
    relativize_project_path,
    sanitize_page_path,
    sanitize_props,
    sanitize_text,
)

from .constants import (
    _CMD_EVENT,
    _message_hash,
    _utc_now_iso,
)
from .schema import STREAM_HEALTH_EVENTS, USAGE_COUNTER_EVENTS


def _normalize_error_message(message: str) -> str:
    norm = re.sub(r'\b(?:0x[0-9a-fA-F]+|\d+)\b', '#', message)
    norm = re.sub(r'\d{2}:\d{2}:\d{2}', 'TIME', norm)
    return norm


def _extract_module_from_tb(tb: Any) -> str:
    """Return relative project callsite ``<app>/path/file.py:func`` if available."""
    if tb is None:
        return ''
    try:
        extracted = traceback.extract_tb(tb)
        if not extracted:
            return ''
        # Prefer the deepest frame inside the repository
        for frame in reversed(extracted):
            rel = relativize_project_path(frame.filename)
            if rel.startswith('<app>/'):
                return f'{rel}:{frame.name}'
        last = extracted[-1]
        return f'{os.path.basename(last.filename)}:{last.name}'
    except Exception:
        return ''


class EventCaptureMixin:
    """Usage, performance, resource, and error events kept in memory and queued for delivery."""

    def track_heartbeat(self, props: Optional[dict[str, Any]] = None) -> None:
        """Record a periodic heartbeat / keep-alive metric event."""
        base_props: dict[str, Any] = {
            'uptime_sec': int(time.monotonic() - getattr(self, '_started_at', time.monotonic())),
        }
        if props:
            base_props.update(props)
        self.track('app_heartbeat', base_props)

    def track_resource_snapshot(self, runtime_context: Optional[dict[str, Any]] = None) -> None:
        """Record a lightweight resource trend snapshot (RAM, VRAM, disk, DB, threads)."""
        props: dict[str, Any] = {
            'uptime_sec': int(time.monotonic() - getattr(self, '_started_at', time.monotonic())),
            'threads_count': threading.active_count(),
        }
        try:
            import psutil
            mem = psutil.virtual_memory()
            props['ram_avail_mb'] = int(mem.available / (1024 * 1024))
            props['ram_used_pct'] = round(float(mem.percent), 1)
            proc = psutil.Process()
            mem_info = proc.memory_info()
            props['rss_mb'] = int(mem_info.rss / (1024 * 1024))
            peak = getattr(mem_info, 'peak_wset', None) or getattr(mem_info, 'rss', 0)
            props['rss_peak_mb'] = int(peak / (1024 * 1024))
        except Exception:
            pass

        try:
            import shutil
            storage_root = resolve_project_path('storage') or 'storage'
            _total, _used, free_b = shutil.disk_usage(storage_root)
            props['disk_free_gb'] = round(free_b / (1024 ** 3), 2)
        except Exception:
            pass

        try:
            db_path = resolve_project_path('config/database.sqlite') or 'config/database.sqlite'
            if os.path.isfile(db_path):
                props['db_size_mb'] = round(os.path.getsize(db_path) / (1024 * 1024), 2)
        except Exception:
            pass

        try:
            import torch
            if torch.cuda.is_available():
                props['vram_used_mb'] = int(torch.cuda.memory_allocated(0) / (1024 * 1024))
                props['vram_total_mb'] = int(torch.cuda.get_device_properties(0).total_memory / (1024 * 1024))
        except Exception:
            pass

        ctx = runtime_context or getattr(self, '_runtime_context', None)
        if ctx:
            try:
                object_counters = ctx.get('object_counters') or {}
                props['counters_total'] = len(object_counters)
                props['counters_running'] = sum(
                    1 for c in list(object_counters.values()) if getattr(c, 'running', False)
                )
            except Exception:
                pass

        self.track('resource_snapshot', props)

    def _enqueue_normalized(self, normalized: dict[str, Any], force: bool = False) -> None:
        """Store normalized event in the local ring buffer and enqueue if enabled."""
        with self._lock:
            self._recent_events.append(normalized)

        event_type = normalized.get('type')
        if not self._enabled:
            return
        if event_type == 'error' and not self._send_errors:
            return
        if event_type == 'usage' and not self._send_usage:
            return

        self._enqueue_command(
            {'_cmd': _CMD_EVENT, '_normalized': True, 'event': normalized},
            force=force,
        )

    def track(self, event: str, props: Optional[dict[str, Any]] = None) -> None:
        """Enqueue a usage event (or fold high-frequency events into the aggregator)."""
        name = str(event or '').strip()
        if not name:
            return

        # Fold noisy view/action events into compact `feature_usage_summary`
        if name in USAGE_COUNTER_EVENTS:
            if self._enabled and self._send_usage:
                self._aggregator.increment_feature(name)
            return

        location = str(props.get('location') or '') if props else ''
        reason = str(props.get('reason') or '') if props else ''

        # Fold camera stream loss/reconnect transitions into `stream_health_window`;
        # still emit immediately on hard `reconnect_limit`.
        if name in STREAM_HEALTH_EVENTS:
            if self._enabled and self._send_usage:
                self._aggregator.record_stream_event(location, name, reason=reason)
            if not (name == 'stream_lost' and reason == 'reconnect_limit'):
                return

        dedup_key = f'usage:{name}:{location}'
        dedup_window = 1.0
        if name in ('stream_performance', 'resource_snapshot', 'doctor_summary', 'feature_usage_summary'):
            dedup_window = 0.0
        if dedup_window > 0.0 and not self._allow_dedup(dedup_key, window_sec=dedup_window):
            return

        item = {
            'id': str(uuid.uuid4()),
            'ts': _utc_now_iso(),
            'type': 'usage',
            'name': name,
            'props': dict(props) if props else {},
        }
        normalized = self._normalize_event(item)
        self._enqueue_normalized(normalized)

    def capture_exception(
        self,
        exc: Optional[BaseException] = None,
        tags: Optional[dict[str, Any]] = None,
        exc_info: Any = None,
        source: str = '',
    ) -> None:
        """
        Capture an exception event with stable fingerprint and aggregated repeat counts.
        The first occurrence in a dedup window emits immediately with ``count=1``;
        repeats are counted in the aggregator and reported on the next flush.
        """
        if self._logging_telemetry_error:
            return

        exc_type = ''
        message = ''
        stack = ''
        tb = None

        resolved_exc_info = None
        if exc_info is True or (exc_info is None and exc is None):
            cur_sys = sys.exc_info()
            if cur_sys[0] is not None:
                resolved_exc_info = cur_sys
        elif isinstance(exc_info, tuple) and len(exc_info) == 3 and exc_info[0] is not None:
            resolved_exc_info = exc_info

        if resolved_exc_info is not None:
            cur_type, cur_val, cur_tb = resolved_exc_info
            tb = cur_tb
            exc_type = getattr(cur_type, '__name__', str(cur_type))
            message = str(cur_val) if cur_val is not None else ''
            try:
                stack = ''.join(traceback.format_exception(cur_type, cur_val, cur_tb))
            except Exception:
                stack = traceback.format_exc()
        elif exc is not None:
            tb = getattr(exc, '__traceback__', None)
            exc_type = type(exc).__name__
            message = str(exc)
            try:
                stack = ''.join(traceback.format_exception(type(exc), exc, tb))
            except Exception:
                stack = traceback.format_exc()
        else:
            stack = traceback.format_exc()
            if 'NoneType: None' in stack:
                stack = ''
            exc_type = 'Error'
            message = 'Exception occurred'

        if not exc_type:
            exc_type = 'Error'
        if not message:
            message = exc_type

        module = _extract_module_from_tb(tb)
        norm_msg = _normalize_error_message(message)
        fingerprint = f'{exc_type}:{module}:{_message_hash(norm_msg)}' if module else f'{exc_type}:{_message_hash(norm_msg)}'

        props = dict(tags) if tags else {}
        if source and 'source' not in props:
            props['source'] = source

        now_iso = _utc_now_iso()
        item = {
            'id': str(uuid.uuid4()),
            'ts': now_iso,
            'type': 'error',
            'name': 'uncaught_exception',
            'props': props,
            'error': {
                'type': exc_type,
                'message': message,
                'stack': stack,
                'fingerprint': fingerprint,
                'module': module,
                'count': 1,
                'first_ts': now_iso,
                'last_ts': now_iso,
            },
        }
        normalized = self._normalize_event(item)
        if not self._aggregator.record_error(fingerprint, normalized, float(self._error_dedup_sec)):
            return
        self._enqueue_normalized(normalized)

    def capture_error_message(
        self,
        message: str,
        tags: Optional[dict[str, Any]] = None,
        source: str = 'logger',
    ) -> None:
        """Capture a non-exception error message with aggregated repeat counts."""
        if self._logging_telemetry_error:
            return
        msg = str(message or '').strip()
        if not msg:
            return

        norm_msg = _normalize_error_message(msg)
        fingerprint = f'LoggedError:{_message_hash(norm_msg)}'

        props = dict(tags) if tags else {}
        if source and 'source' not in props:
            props['source'] = source

        now_iso = _utc_now_iso()
        item = {
            'id': str(uuid.uuid4()),
            'ts': now_iso,
            'type': 'error',
            'name': 'logged_error',
            'props': props,
            'error': {
                'type': 'LoggedError',
                'message': msg,
                'stack': '',
                'fingerprint': fingerprint,
                'module': '',
                'count': 1,
                'first_ts': now_iso,
                'last_ts': now_iso,
            },
        }
        normalized = self._normalize_event(item)
        if not self._aggregator.record_error(fingerprint, normalized, float(self._error_dedup_sec)):
            return
        self._enqueue_normalized(normalized)

    def capture_client_error(
        self,
        message: str,
        url: str = '',
        line: int = 0,
        col: int = 0,
        stack: str = '',
        breadcrumbs: Optional[list] = None,
        error_type: str = 'JavaScriptError',
    ) -> None:
        """Capture a client-side JavaScript error preserving safe ``page_path`` and structured breadcrumbs."""
        msg = str(message or '').strip()
        if not msg:
            return

        page_path = sanitize_page_path(url)
        safe_line = int(line) if line else 0
        safe_col = int(col) if col else 0
        norm_msg = _normalize_error_message(msg)
        fingerprint = f'JS:{_message_hash(norm_msg)}:{page_path}:{safe_line}'

        clean_breadcrumbs = []
        if isinstance(breadcrumbs, list):
            for b in breadcrumbs[-15:]:
                if isinstance(b, dict):
                    clean_breadcrumbs.append(sanitize_props(b))

        now_iso = _utc_now_iso()
        item = {
            'id': str(uuid.uuid4()),
            'ts': now_iso,
            'type': 'error',
            'name': 'client_javascript_error',
            'props': {
                'page_path': page_path,
                'line': safe_line,
                'col': safe_col,
                'source': 'js',
                'breadcrumbs': clean_breadcrumbs,
            },
            'error': {
                'type': sanitize_text(str(error_type or 'JavaScriptError'), max_chars=80),
                'message': msg,
                'stack': stack,
                'fingerprint': fingerprint,
                'module': page_path,
                'count': 1,
                'first_ts': now_iso,
                'last_ts': now_iso,
            },
        }
        normalized = self._normalize_event(item)
        if not self._aggregator.record_error(fingerprint, normalized, float(self._error_dedup_sec)):
            return
        self._enqueue_normalized(normalized)

    def track_performance(self, props: dict[str, Any]) -> None:
        """Record a stream / detection performance metric event."""
        self.track('stream_performance', props)

    def capture_thread_exception(self, args: Any) -> None:
        """Report an exception that killed a background thread."""
        try:
            exc = getattr(args, 'exc_value', None)
            if exc is None:
                return
            thread = getattr(args, 'thread', None)
            name = getattr(thread, 'name', '') or ''
            self.capture_exception(
                exc,
                tags={'thread': name},
                source='threading.excepthook',
            )
        except Exception:
            pass

    def capture_delivery_failure(
        self,
        status_code: Optional[int],
        failures: int,
        retry_in_sec: float,
    ) -> None:
        """Report that the telemetry endpoint has refused batches repeatedly."""
        if not self._allow_dedup('delivery_failure', window_sec=float(self._flush_interval_sec)):
            return
        self.track('delivery_failure', {
            'failures': int(failures),
            'status': status_code,
            'retry_in_sec': int(retry_in_sec),
        })

    def capture_spill_failure(self, exc: BaseException) -> None:
        """Report that the backlog could not be written to disk."""
        if not self._allow_dedup('spill_failure', window_sec=300.0):
            return
        self.track('spill_failure', {'error': f'{type(exc).__name__}: {exc}'})

    def capture_startup_failure(self, exc: BaseException) -> None:
        """Report a crash that happened while the application was starting."""
        self.capture_exception(exc, source='startup')
        self.track('startup_failed', {
            'error': f'{type(exc).__name__}: {exc}',
            'app_version': APP_VERSION,
        })

    def _allow_dedup(self, key: str, window_sec: Optional[float] = None) -> bool:
        """Check if a deduplication key is allowed within the given time window."""
        now = time.monotonic()
        effective_window = float(self._error_dedup_sec) if window_sec is None else float(window_sec)
        with self._lock:
            last = self._dedup.get(key)
            if last is not None and (now - last) < effective_window:
                return False
            self._dedup[key] = now

            if len(self._dedup) > 500:
                cutoff = now - max(effective_window, float(self._error_dedup_sec))
                self._dedup = {k: v for k, v in self._dedup.items() if v >= cutoff}

            return True

    def _normalize_event(self, item: dict[str, Any]) -> dict[str, Any]:
        """Sanitize and normalize a raw event payload once before storage/transport."""
        max_stack = self._max_stack_chars
        event: dict[str, Any] = {
            'id': item.get('id') or str(uuid.uuid4()),
            'ts': item.get('ts') or _utc_now_iso(),
            'type': item.get('type') or 'usage',
            'name': item.get('name') or 'unknown',
            'props': sanitize_props(item.get('props')),
        }
        error = item.get('error')
        if isinstance(error, dict):
            err_payload: dict[str, Any] = {
                'type': sanitize_text(str(error.get('type') or ''), max_chars=200),
                'message': sanitize_text(str(error.get('message') or ''), max_chars=1000),
                'stack': sanitize_text(str(error.get('stack') or ''), max_chars=max_stack),
            }
            if error.get('fingerprint'):
                err_payload['fingerprint'] = str(error['fingerprint'])[:128]
            if error.get('module'):
                err_payload['module'] = sanitize_text(str(error['module']), max_chars=200)
            if error.get('count') is not None:
                try:
                    err_payload['count'] = max(1, int(error['count']))
                except (TypeError, ValueError):
                    err_payload['count'] = 1
            if error.get('first_ts'):
                err_payload['first_ts'] = str(error['first_ts'])
            if error.get('last_ts'):
                err_payload['last_ts'] = str(error['last_ts'])
            event['error'] = err_payload
        feedback = item.get('feedback')
        if isinstance(feedback, dict):
            event['feedback'] = {
                'comment': sanitize_text(str(feedback.get('comment') or ''), max_chars=2000),
                'email': sanitize_text(str(feedback.get('email') or ''), max_chars=120),
                'logs': sanitize_text(str(feedback.get('logs') or ''), max_chars=12000),
            }
        return event
