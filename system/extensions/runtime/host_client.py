# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""
Worker-side client for the CVCounter Extension Host API.

This module only depends on the standard library so it can be imported inside
spawned extension processes without loading the web application.
"""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from typing import Any

_ALLOWED_LOG_LEVELS = {"debug", "info", "warning", "error"}
_MAX_MESSAGE_LENGTH = 2000


class HostError(RuntimeError):
    """Raised when a host call is rejected, times out, or is unavailable."""


class HostClient:
    """
    Synchronous request/response client and pushed-event reader for a worker.

    All methods are safe to call from the extension worker thread. Requests are
    serialized per worker, which keeps response correlation simple for the
    common single-worker-thread extension model.
    """

    def __init__(
            self,
            request_queue: Any,
            response_queue: Any,
            push_queue: Any = None,
            *,
            log_sink: Callable[[dict[str, Any]], None] | None = None,
            default_timeout: float = 5.0,
    ) -> None:
        """
        Initialize the host client.

        Args:
            request_queue: Queue carrying requests from the worker to the host.
            response_queue: Queue carrying correlated responses from the host.
            push_queue: Optional queue carrying events pushed by the host.
            log_sink: Non-blocking callable used for log records.
            default_timeout: Default request timeout in seconds.

        Returns:
            None
        """
        self._requests = request_queue
        self._responses = response_queue
        self._push = push_queue
        self._log_sink = log_sink
        self._default_timeout = max(0.1, float(default_timeout))
        self._lock = threading.Lock()
        self._sequence = 0

    def request(
            self,
            method: str,
            params: Mapping[str, Any] | None = None,
            *,
            timeout: float | None = None,
    ) -> Any:
        """
        Call a host method and wait for its result.

        Args:
            method: Host method name (for example ``storage.get``).
            params: JSON-serializable parameters object.
            timeout: Optional timeout in seconds.

        Returns:
            The result returned by the host method.
        """
        if not isinstance(method, str) or not method:
            raise HostError("Host method must be a non-empty string")
        if params is not None and not isinstance(params, Mapping):
            raise HostError("Host request params must be an object")
        effective_timeout = self._default_timeout if timeout is None else max(0.1, float(timeout))

        with self._lock:
            self._sequence += 1
            request_id = self._sequence
            payload = {"id": request_id, "method": method, "params": dict(params or {})}
            try:
                self._requests.put(payload, timeout=effective_timeout)
            except (queue.Full, OSError, ValueError) as exc:
                raise HostError(f"Host request queue is unavailable: {exc}") from exc

            deadline = time.monotonic() + effective_timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise HostError(f"Host request '{method}' timed out")
                try:
                    message = self._responses.get(timeout=remaining)
                except queue.Empty as exc:
                    raise HostError(f"Host request '{method}' timed out") from exc
                except (EOFError, OSError, ValueError) as exc:
                    raise HostError(f"Host response channel is closed: {exc}") from exc
                if not isinstance(message, dict) or message.get("id") != request_id:
                    continue
                if message.get("ok"):
                    return message.get("result")
                raise HostError(str(message.get("error") or f"Host request '{method}' failed"))

    def info(self) -> dict[str, Any]:
        """
        Return extension-scoped host information.

        Returns:
            dict: Extension-scoped host information.
        """
        return self.request("info")

    def get_config(self) -> dict[str, Any]:
        """
        Return the latest resolved global and per-camera settings.

        Returns:
            dict: Latest resolved global and per-camera settings.
        """
        return self.request("config.get")

    def storage_get(self, key: str, *, timeout: float | None = None) -> Any:
        """
        Read a JSON value from the extension's namespaced storage.

        Args:
            key: Storage key.
            timeout: Optional timeout in seconds.

        Returns:
            Any: JSON-serializable value.
        """
        return self.request("storage.get", {"key": key}, timeout=timeout)

    def storage_set(self, key: str, value: Any, *, timeout: float | None = None) -> None:
        """
        Persist a JSON value in the extension's namespaced storage.

        Args:
            key: Storage key.
            value: JSON-serializable value.
            timeout: Optional timeout in seconds.

        Returns:
            None
        """
        self.request("storage.set", {"key": key, "value": value}, timeout=timeout)

    def storage_delete(self, key: str, *, timeout: float | None = None) -> bool:
        """
        Delete a stored value and return whether it existed.

        Args:
            key: Storage key.
            timeout: Optional timeout in seconds.

        Returns:
            bool: Whether the value existed.
        """
        result = self.request("storage.delete", {"key": key}, timeout=timeout)
        return bool(isinstance(result, Mapping) and result.get("deleted"))

    def subscribe(self, *names: str | Iterable[str]) -> list[str]:
        """
        Subscribe to EventBus events matching exact names or prefix patterns.
        Example: ``host.subscribe("counter.*", "extension.other.ready")``.

        Args:
            names: EventBus subscription names.

        Returns:
            list[str]: Normalized subscription names.
        """
        normalized: list[str] = []
        for item in names:
            if isinstance(item, str):
                normalized.append(item)
            elif isinstance(item, Iterable):
                normalized.extend(str(part) for part in item)
            else:
                raise HostError("Subscription names must be strings")
        result = self.request("events.subscribe", {"names": normalized})
        if isinstance(result, Mapping) and isinstance(result.get("names"), list):
            return [str(name) for name in result["names"]]
        return normalized

    def unsubscribe(self) -> None:
        """
        Remove all event subscriptions for this extension.

        Returns:
            None
        """
        self.request("events.unsubscribe")

    def poll_events(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """
        Return already pushed events without blocking.

        Args:
            limit: Maximum number of events to return.

        Returns:
            list[dict[str, Any]]: List of pushed events.
        """
        if self._push is None:
            return []
        events: list[dict[str, Any]] = []
        for _ in range(max(1, min(int(limit), 1000))):
            try:
                event = self._push.get_nowait()
            except (queue.Empty, EOFError, OSError, ValueError):
                break
            if isinstance(event, dict):
                events.append(event)
        return events

    def wait_event(self, *, timeout: float = 0.5) -> dict[str, Any] | None:
        """
        Wait for one pushed event and return it, or None on timeout.

        Args:
            timeout: Optional timeout in seconds.

        Returns:
            dict[str, Any] | None: Pushed event or None on timeout.
        """
        if self._push is None:
            return None
        try:
            event = self._push.get(timeout=max(0.0, float(timeout)))
        except (queue.Empty, EOFError, OSError, ValueError):
            return None
        return event if isinstance(event, dict) else None

    def log(self, level: str, message: str, **fields: Any) -> None:
        """
        Send a log record to the core application log. Never blocks the worker.

        Args:
            level: Log level.
            message: Log message.
            **fields: Additional log fields.

        Returns:
            None
        """
        if self._log_sink is None:
            return
        safe_level = str(level or "info").lower()
        if safe_level not in _ALLOWED_LOG_LEVELS:
            safe_level = "info"
        record: dict[str, Any] = {
            "type": "log",
            "level": safe_level,
            "message": str(message)[:_MAX_MESSAGE_LENGTH],
        }
        if fields:
            record["fields"] = {str(key): fields[key] for key in list(fields)[:16]}
        try:
            self._log_sink(record)
        except Exception:
            pass
