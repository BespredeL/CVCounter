# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Example extension worker: forward selected events to a webhook."""

from __future__ import annotations
import fnmatch
import json
import time
import urllib.error
import urllib.request
from typing import Any


def _as_string_list(value: Any, fallback: list[str]) -> list[str]:
    """
    Coerce a configured list setting into a clean list of strings.

    Args:
        value: The value to coerce.
        fallback: The fallback value.

    Returns:
        A list of strings.
    """
    if not isinstance(value, list):
        return list(fallback)
    result = [str(item).strip() for item in value if str(item).strip()]
    return result or list(fallback)


def _matches_any(name: str, patterns: list[str]) -> bool:
    """
    Match an event name against exact names or ``*`` patterns.

    Args:
        name: The event name to match.
        patterns: The patterns to match against.

    Returns:
        A boolean indicating whether the event name matches any of the patterns.
    """
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def _build_headers(settings: dict[str, Any]) -> dict[str, str]:
    """
    Build outbound request headers from extra headers and optional token.

    Args:
        settings: The settings to build headers from.

    Returns:
        A dictionary of headers.
    """
    headers = {"Content-Type": "application/json"}
    extra = settings.get("headers")
    if isinstance(extra, dict):
        for key, value in extra.items():
            key_text = str(key).strip()
            if key_text:
                headers[key_text] = str(value)
    token = settings.get("token")
    if isinstance(token, str) and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


class WebhookDemo:
    """Subscribe to core events and POST matching payloads to a configured URL."""

    def __init__(self) -> None:
        """
        Initialize the WebhookDemo extension.

        Returns:
            None
        """
        self.context = None
        self.host = None
        self._delivered = 0
        self._failed = 0
        self._last_status = "idle"

    def initialize(self, context) -> None:
        """
        Initialize the WebhookDemo extension.

        Args:
            context: The context to initialize the extension with.

        Returns:
            None
        """
        self.context = context
        self.host = context.host

    def _load_settings(self) -> dict[str, Any]:
        """
        Read the latest settings through the Host API, falling back to context.

        Returns:
            A dictionary of settings.
        """
        try:
            payload = self.host.get_config() if self.host is not None else {}
            settings = payload.get("config") if isinstance(payload, dict) else None
            if isinstance(settings, dict):
                return settings
        except Exception:
            pass
        return dict(getattr(self.context, "config", {}) or {})

    def _post(self, endpoint: str, headers: dict[str, str], body: bytes, timeout: float) -> None:
        """
        Post a request to the endpoint.

        Args:
            endpoint: The endpoint to post to.
            headers: The headers to post with.
            body: The body to post.
            timeout: The timeout to post with.

        Returns:
            None
        """
        request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if not 200 <= int(response.status) < 300:
                raise RuntimeError(f"HTTP {response.status}")

    def _deliver(self, event: dict[str, Any], stop_event) -> None:
        """
        Deliver an event to the endpoint.

        Args:
            event: The event to deliver.
            stop_event: The event to stop the delivery.

        Returns:
            None
        """
        settings = self._load_settings()
        endpoint = str(settings.get("endpoint") or "").strip()
        if not endpoint.startswith(("http://", "https://")):
            return
        headers = _build_headers(settings)
        try:
            timeout = float(settings.get("timeout", 5) or 5)
        except (TypeError, ValueError):
            timeout = 5.0
        timeout = max(1.0, min(timeout, 30.0))
        body = json.dumps(event, ensure_ascii=False, allow_nan=False).encode("utf-8")

        last_error = ""
        for attempt in range(3):
            if stop_event.is_set():
                return
            try:
                self._post(endpoint, headers, body, timeout)
                self._delivered += 1
                self._last_status = "delivered"
                self._persist_state(endpoint)
                return
            except (OSError, urllib.error.URLError, RuntimeError) as exc:
                last_error = str(exc)
                if attempt < 2:
                    stop_event.wait(0.5 * (attempt + 1))
        self._failed += 1
        self._last_status = "failed"
        self._persist_state(endpoint)
        if self.host is not None:
            self.host.log("warning", "Webhook delivery failed", endpoint=endpoint, error=last_error)

    def _persist_state(self, endpoint: str) -> None:
        """
        Best-effort state persistence through extension storage.

        Args:
            endpoint: The endpoint to persist the state to.

        Returns:
            None
        """
        if self.host is None:
            return

        try:
            self.host.storage_set("state", {
                "delivered": self._delivered,
                "failed": self._failed,
                "last_status": self._last_status,
                "endpoint": endpoint,
                "updated_at": int(time.time()),
            })
        except Exception:
            pass

    def run(self, stop_event, emit) -> None:
        """
        Run the WebhookDemo extension.

        Args:
            stop_event: The event to stop the extension.
            emit: The function to emit events.

        Returns:
            None
        """
        if self.host is None:
            emit({"type": "ready", "message": "Host API unavailable"})
            return
        self.host.subscribe("counter.*", "camera.stopped", "settings.changed")
        emit({"type": "ready", "message": "Webhook demo started"})

        while not stop_event.is_set():
            event = self.host.wait_event(timeout=0.25)
            if not event:
                continue
            name = event.get("name")
            settings = self._load_settings()
            wanted = _as_string_list(settings.get("events"), ["counter.saved"])
            if not isinstance(name, str) or not _matches_any(name, wanted):
                if name == "settings.changed":
                    emit({"type": "status", "status": "config_reloaded"})
                continue
            try:
                self._deliver(event, stop_event)
            except Exception as exc:
                self._failed += 1
                self._last_status = "failed"
                self.host.log("error", "Unexpected webhook error", error=str(exc))
                self._persist_state(str(settings.get("endpoint") or ""))
            emit({
                "type": "status",
                "status": self._last_status,
                "delivered": self._delivered,
                "failed": self._failed,
                "event_name": name,
            })
            if self._last_status == "failed":
                self._persist_state(str(settings.get("endpoint") or ""))

    def stop(self) -> None:
        """
        Stop the WebhookDemo extension.

        Returns:
            None
        """
        return

    def shutdown(self) -> None:
        """
        Shutdown the WebhookDemo extension.

        Returns:
            None
        """
        return
