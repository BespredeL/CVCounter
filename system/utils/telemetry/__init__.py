# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from __future__ import annotations

import atexit
from collections import deque
import json
import os
import queue
import threading
import time
import uuid
from typing import Any, Optional

from system.utils.paths import ensure_parent_dir, resolve_project_path

from .aggregator import TelemetryAggregator
from .constants import (
    CLIENT_RATE_LIMIT_MAX,
    CLIENT_RATE_LIMIT_WINDOW_SEC,
    DEFAULT_ENDPOINT,
    INSTALL_ID_FILE,
    LAST_SEND_FILE,
    MAX_BATCH_SIZE_LIMIT,
    MAX_ERROR_DEDUP_SEC,
    MAX_FLUSH_INTERVAL_SEC,
    MAX_QUEUE_SIZE_LIMIT,
    MAX_STACK_CHARS_LIMIT,
    MAX_TIMEOUT_SEC,
    QUARANTINE_FILE,
    QUEUE_FILE,
    QUEUE_STATUS_CACHE_TTL_SEC,
    SCHEMA_VERSION,
    _CMD_SHUTDOWN,
    _safe_int,
)
from .doctor import DoctorMixin
from .events import EventCaptureMixin
from .feedback import FeedbackMixin
from .transport import TransportMixin
from .worker import QueueWorkerMixin

__all__ = ['TelemetryManager', 'get_telemetry', 'SCHEMA_VERSION']


class TelemetryManager(
    EventCaptureMixin,
    FeedbackMixin,
    DoctorMixin,
    QueueWorkerMixin,
    TransportMixin,
):
    """Singleton fire-and-forget telemetry and diagnostics manager (Schema v2)."""

    _instance: Optional['TelemetryManager'] = None
    _init_lock = threading.Lock()

    def __new__(cls) -> 'TelemetryManager':
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self) -> None:
        if getattr(self, '_initialized', False):
            return
        self._initialized = True
        self._lock = threading.RLock()
        self._enabled = True
        self._send_errors = True
        self._send_usage = True
        self._endpoint = DEFAULT_ENDPOINT
        self._flush_interval_sec = 3600
        self._max_batch_size = 200
        self._max_queue_size = 400
        self._max_stack_chars = 8000
        self._error_dedup_sec = 600
        self._timeout_sec = 10
        self._hmac_secret = ''
        self._compress = True
        self._queue: queue.Queue = queue.Queue(maxsize=400)
        self._worker: Optional[threading.Thread] = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._dedup: dict[str, float] = {}
        self._aggregator = TelemetryAggregator()
        self._dropped = 0
        self._dropped_window = 0
        self._dropped_by_reason: dict[str, int] = {}
        self._loop_errors = 0
        self._restarts = 0
        self._restart_streak = 0
        self._restart_streak_at: Optional[float] = None
        self._restart_blocked_until = 0.0
        self._next_send_at = 0.0
        self._backoff_sec = 0.0
        self._consecutive_failures = 0
        self._doctor_summary_due = False
        self._location_aliases: dict[str, str] = self._load_location_aliases()
        self._pending: list[dict[str, Any]] = []
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=100)
        self._system_cache: Optional[dict[str, Any]] = None
        self._system_cache_at = 0.0
        self._disk_status_cache: Optional[tuple[float, dict[str, int]]] = None
        self._client_rate_buckets: dict[str, list[float]] = {}
        self._runtime_context: Optional[dict[str, Any]] = None
        self._logging_telemetry_error = False
        self._started_at = time.monotonic()
        self._install_id = self._load_or_create_install_id()
        atexit.register(self._checkpoint_on_exit)

    # ------------------------------------------------------------------
    # Configuration / lifecycle
    # ------------------------------------------------------------------

    def configure(self, config_manager: Any, runtime_context: Optional[dict[str, Any]] = None) -> None:
        """Apply telemetry settings from ConfigManager and start/stop worker cleanly."""
        telemetry = config_manager.get('telemetry') or {}
        if not isinstance(telemetry, dict):
            telemetry = {}

        stop_worker = False
        with self._lock:
            self._runtime_context = runtime_context
            new_enabled = bool(telemetry.get('enabled', True))
            was_enabled = self._enabled
            self._enabled = new_enabled
            self._send_errors = bool(telemetry.get('send_errors', True))
            self._send_usage = bool(telemetry.get('send_usage', True))
            endpoint = telemetry.get('endpoint') or DEFAULT_ENDPOINT
            self._endpoint = str(endpoint).strip() or DEFAULT_ENDPOINT
            self._flush_interval_sec = _safe_int(
                telemetry.get('flush_interval_sec'), 3600, maximum=MAX_FLUSH_INTERVAL_SEC)
            self._max_batch_size = _safe_int(
                telemetry.get('max_batch_size'), 200, maximum=MAX_BATCH_SIZE_LIMIT)
            self._max_queue_size = _safe_int(
                telemetry.get('max_queue_size'), 400, maximum=MAX_QUEUE_SIZE_LIMIT)
            self._max_stack_chars = _safe_int(
                telemetry.get('max_stack_chars'), 8000, maximum=MAX_STACK_CHARS_LIMIT)
            self._error_dedup_sec = _safe_int(
                telemetry.get('error_dedup_sec'), 600, maximum=MAX_ERROR_DEDUP_SEC)
            self._timeout_sec = _safe_int(telemetry.get('timeout_sec'), 10, maximum=MAX_TIMEOUT_SEC)
            self._hmac_secret = str(telemetry.get('hmac_secret') or '')
            self._compress = bool(telemetry.get('compress', True))
            worker_running = self._worker is not None and self._worker.is_alive()
            queue_resized = self._queue.maxsize != self._max_queue_size
            if not worker_running:
                self._queue = queue.Queue(maxsize=self._max_queue_size)
            if was_enabled and not new_enabled and worker_running:
                stop_worker = True

        if queue_resized and worker_running and not stop_worker:
            self._log_local(
                f'Telemetry max_queue_size changed to {self._max_queue_size}, '
                'restart the application to apply it'
            )

        if stop_worker:
            self._stop.set()
            self._wake.set()
        elif self._enabled:
            with self._lock:
                self._stop.clear()
            self._ensure_worker()

    def set_runtime_context(self, runtime_context: Optional[dict[str, Any]]) -> None:
        with self._lock:
            self._runtime_context = runtime_context

    def shutdown(self, timeout: float = 2.0) -> None:
        """Best-effort flush and stop worker without blocking the app long."""
        if self._worker is None or not self._worker.is_alive():
            return
        self._enqueue_command({'_cmd': _CMD_SHUTDOWN}, force=True)
        self._wake.set()
        self._worker.join(timeout=max(0.1, float(timeout)))
        self._stop.set()

    def allow_client_request(self, client_ip: str) -> bool:
        """Simple per-IP sliding-window rate limiter for browser telemetry ingestion."""
        key = str(client_ip or 'unknown')[:64]
        now = time.monotonic()
        cutoff = now - CLIENT_RATE_LIMIT_WINDOW_SEC
        with self._lock:
            hits = [t for t in self._client_rate_buckets.get(key, []) if t >= cutoff]
            if len(hits) >= CLIENT_RATE_LIMIT_MAX:
                self._client_rate_buckets[key] = hits
                return False
            hits.append(now)
            self._client_rate_buckets[key] = hits
            if len(self._client_rate_buckets) > 256:
                self._client_rate_buckets = {
                    k: v for k, v in self._client_rate_buckets.items() if v and v[-1] >= cutoff
                }
            return True

    # ------------------------------------------------------------------
    # Public status API
    # ------------------------------------------------------------------

    def get_last_send_status(self) -> Optional[dict[str, Any]]:
        path = resolve_project_path(LAST_SEND_FILE) or LAST_SEND_FILE
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError, TypeError):
            return None

    def _get_disk_queue_counts(self) -> dict[str, int]:
        now = time.monotonic()
        with self._lock:
            if self._disk_status_cache is not None and (now - self._disk_status_cache[0]) < QUEUE_STATUS_CACHE_TTL_SEC:
                return dict(self._disk_status_cache[1])

        path = resolve_project_path(QUEUE_FILE) or QUEUE_FILE
        disk_events_count = 0
        disk_bytes = 0
        try:
            if os.path.isfile(path):
                disk_bytes = os.path.getsize(path)
                with open(path, 'r', encoding='utf-8') as handle:
                    disk_events_count = sum(1 for line in handle if line.strip())
        except OSError:
            pass

        quarantine_path = resolve_project_path(QUARANTINE_FILE) or QUARANTINE_FILE
        quarantine_count = 0
        try:
            if os.path.isfile(quarantine_path):
                with open(quarantine_path, 'r', encoding='utf-8') as handle:
                    quarantine_count = sum(1 for line in handle if line.strip())
        except OSError:
            pass

        counts = {
            'disk_events_count': disk_events_count,
            'disk_bytes': disk_bytes,
            'quarantine_count': quarantine_count,
        }
        with self._lock:
            self._disk_status_cache = (now, counts)
        return dict(counts)

    def get_queue_status(self) -> dict[str, Any]:
        """Return diagnostic status and queue statistics for UI (disk reads cached)."""
        disk = self._get_disk_queue_counts()
        with self._lock:
            pending_count = len(self._pending)
            recent_count = len(self._recent_events)
            dropped_count = self._dropped
            dropped_window = self._dropped_window
            dropped_by_reason = dict(self._dropped_by_reason)
            loop_errors = self._loop_errors
            restarts = self._restarts

        worker = self._worker
        return {
            'schema_version': SCHEMA_VERSION,
            'enabled': self._enabled,
            'pending_count': pending_count,
            'recent_count': recent_count,
            'disk_events_count': disk['disk_events_count'],
            'disk_bytes': disk['disk_bytes'],
            'quarantine_count': disk['quarantine_count'],
            'dropped_count': dropped_count,
            'dropped_window': dropped_window,
            'dropped_by_reason': dropped_by_reason,
            'worker_alive': bool(worker is not None and worker.is_alive()),
            'loop_errors': loop_errors,
            'restarts': restarts,
            'next_retry_sec': round(self._send_delay_sec(), 1),
            'delivery_last': self.get_delivery_history(limit=5),
            'last_send': self.get_last_send_status(),
            'install_id': self._install_id,
        }

    @property
    def install_id(self) -> str:
        return self._install_id

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def dropped_count(self) -> int:
        return self._dropped

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load_or_create_install_id(self) -> str:
        path = resolve_project_path(INSTALL_ID_FILE) or INSTALL_ID_FILE
        try:
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as handle:
                    value = handle.read().strip()
                if value:
                    return value
        except OSError:
            pass
        install_id = str(uuid.uuid4())
        try:
            ensure_parent_dir(path)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(install_id)
        except OSError:
            pass
        return install_id

    def _log_local(self, message: str) -> None:
        if self._logging_telemetry_error:
            return
        self._logging_telemetry_error = True
        try:
            from system.utils.logger import Logger
            Logger().warning(message)
        except Exception:
            pass
        finally:
            self._logging_telemetry_error = False


def get_telemetry() -> TelemetryManager:
    """Return the process-wide TelemetryManager singleton."""
    return TelemetryManager()
