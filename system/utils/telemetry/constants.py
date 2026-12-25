# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from __future__ import annotations

from collections import namedtuple
from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Any, Optional

SCHEMA_VERSION = 2
DEFAULT_ENDPOINT = 'https://bespredel.name/api/cvcounter/telemetry'
DEFAULT_LOG_PATH = 'storage/logs/cvcounter.log'
TELEMETRY_DIR = 'storage/telemetry'
INSTALL_ID_FILE = 'storage/telemetry/install_id'
QUEUE_FILE = 'storage/telemetry/queue.jsonl'
QUARANTINE_FILE = 'storage/telemetry/quarantine.jsonl'
DELIVERY_FILE = 'storage/telemetry/delivery.jsonl'
LAST_SEND_FILE = 'storage/telemetry/last_send.json'
LOCATIONS_FILE = 'storage/telemetry/locations.json'
MAX_QUEUE_DISK_BYTES = 512 * 1024
MAX_QUARANTINE_LINES = 200
MAX_SPILL_ATTEMPTS = 3
SPILL_KEEP_RATIO = 0.6
MAX_DELIVERY_LINES = 200
MAX_LOCATION_ALIASES = 200

WORKER_RESTART_WINDOW_SEC = 60.0
WORKER_RESTART_LIMIT = 3
WORKER_RESTART_COOLDOWN_SEC = 60.0

CHECKPOINT_MAX_SEC = 300.0
BACKOFF_START_SEC = 60.0
BACKOFF_MAX_SEC = 900.0
BACKOFF_JITTER_RATIO = 0.2
SCHEDULE_JITTER_RATIO = 0.05
DELIVERY_FAILURE_REPORT_AFTER = 3
RESOURCE_SNAPSHOT_INTERVAL_SEC = 3600.0
HEARTBEAT_INTERVAL_SEC = 86400.0
QUEUE_STATUS_CACHE_TTL_SEC = 3.0

CLIENT_RATE_LIMIT_MAX = 30
CLIENT_RATE_LIMIT_WINDOW_SEC = 60.0

MAX_FLUSH_INTERVAL_SEC = 86400
MAX_BATCH_SIZE_LIMIT = 500
MAX_QUEUE_SIZE_LIMIT = 5000
MAX_STACK_CHARS_LIMIT = 100000
MAX_ERROR_DEDUP_SEC = 86400
MAX_TIMEOUT_SEC = 60

_CMD_EVENT = 'event'
_CMD_FLUSH = 'flush'
_CMD_MANUAL = 'manual'
_CMD_SHUTDOWN = 'shutdown'

PostResult = namedtuple(
    'PostResult',
    ['ok', 'message', 'status_code', 'verdict', 'retry_after', 'latency_ms', 'bytes'],
)


def _utc_now_iso() -> str:
    """Return the current UTC time in ISO format."""
    return _utc_iso_from_epoch(time.time())


def _utc_iso_in(seconds: float) -> str:
    """Return the UTC time reached after a delay, in ISO format."""
    return _utc_iso_from_epoch(time.time() + seconds)


def _utc_iso_from_epoch(epoch: float) -> str:
    """Format a POSIX timestamp as a UTC ISO string."""
    return (
        datetime.fromtimestamp(epoch, timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace('+00:00', 'Z')
    )


def _safe_int(value: Any, default: int, minimum: int = 1, maximum: Optional[int] = None) -> int:
    """Convert a value to an integer, clamping it into the accepted range."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if maximum is not None:
        parsed = min(parsed, maximum)
    return parsed if parsed >= minimum else default


def _message_hash(message: str) -> str:
    """Generate a SHA-256 hash prefix of a message."""
    return hashlib.sha256(message.encode('utf-8', errors='replace')).hexdigest()[:16]


def _location_alias(name: str, salt: str = '') -> str:
    """
    Return the stable pseudonym a camera label is sent as.

    When salted with ``install_id``, the same camera keeps one stable 8-char hex id
    on that installation while preventing cross-install correlation.
    """
    normalized = str(name).strip().casefold()
    payload = f'{salt}:{normalized}' if salt else normalized
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:8]


def _dataset_alias(name: str, salt: str = '') -> str:
    """Return the stable pseudonym a dataset name is sent as (salted per install when given)."""
    normalized = str(name).strip().casefold()
    payload = f'{salt}:{normalized}' if salt else normalized
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:8]


def _read_spill_record(raw: str) -> tuple[int, Optional[dict[str, Any]]]:
    """Parse one spilled queue line into its attempt counter and event."""
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return 0, None
    if not isinstance(parsed, dict):
        return 0, None
    event = parsed.get('event')
    if isinstance(event, dict):
        return _safe_int(parsed.get('attempts'), 1), event
    # Queues written before the attempt counter stored bare events
    return 1, parsed


def _write_spill_record(attempts: int, event: dict[str, Any]) -> str:
    """Serialize one spilled queue line."""
    return json.dumps({'attempts': int(attempts), 'event': event}, ensure_ascii=False)


def _classify_post_failure(status_code: Optional[int]) -> str:
    """Classify a failed batch delivery as 'retry' or 'permfail'."""
    if status_code is None:
        return 'retry'
    if status_code in (408, 425, 429) or status_code >= 500:
        return 'retry'
    if 400 <= status_code < 500:
        return 'permfail'
    return 'retry'


__all__ = [name for name in globals() if not name.startswith('__')]
