# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Bounded in-process event bus for core and extension lifecycle events."""
from __future__ import annotations

import copy
import json
import queue
import threading
import time
from collections import deque
from collections.abc import Iterable
from typing import Any


class EventBus:
    """
    Non-blocking pub/sub with a bounded recent-event history.

    Publishing never waits for a subscriber. Slow consumers lose events and can
    inspect their dropped counter; the bounded history is intended for diagnostics
    and API polling, not durable delivery.
    """

    def __init__(self, history_size: int = 1000, max_payload_bytes: int = 65536) -> None:
        """
        Initialize the event bus.

        Args:
            history_size: The size of the event history.
            max_payload_bytes: The maximum size of the event payload.

        Returns:
            None
        """
        if history_size < 1:
            raise ValueError("history_size must be positive")
        if max_payload_bytes < 256:
            raise ValueError("max_payload_bytes must be at least 256")
        self._history: deque[dict[str, Any]] = deque(maxlen=history_size)
        self._max_payload_bytes = max_payload_bytes
        self._subscribers: dict[str, dict[str, Any]] = {}
        self._sequence = 0
        self._lock = threading.RLock()

    def publish(
            self,
            name: str,
            payload: dict[str, Any] | None = None,
            *,
            source_extension: str | None = None,
    ) -> dict[str, Any]:
        """
        Publish an event.

        Args:
            name: The name of the event.
            payload: The payload of the event.
            source_extension: The source extension of the event.

        Returns:
            The event.
        """
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise ValueError("Event name must be a non-empty string of at most 128 characters")

        raw_payload = payload if payload is not None else {}
        if not isinstance(raw_payload, dict):
            raise TypeError("Event payload must be an object")

        serialized = json.dumps(raw_payload, ensure_ascii=False, allow_nan=False)
        if len(serialized.encode("utf-8")) > self._max_payload_bytes:
            raise ValueError("Event payload exceeds the configured size limit")
        safe_payload = json.loads(serialized)

        with self._lock:
            self._sequence += 1
            event = {
                "id": self._sequence,
                "name": name.strip(),
                "timestamp": time.time(),
                "source_extension": source_extension,
                "payload": safe_payload,
            }
            self._history.append(event)
            for subscriber in self._subscribers.values():
                names = subscriber["names"]
                if names is not None and name not in names:
                    continue
                try:
                    subscriber["queue"].put_nowait(copy.deepcopy(event))
                except queue.Full:
                    subscriber["dropped"] += 1
            return copy.deepcopy(event)

    def subscribe(
            self,
            *,
            max_queue_size: int = 128,
            names: Iterable[str] | None = None,
    ) -> str:
        """
        Subscribe to an event.

        Args:
            max_queue_size: The maximum size of the event queue.
            names: The names of the events to subscribe to.

        Returns:
            The token of the subscriber.
        """
        if isinstance(max_queue_size, bool) or not isinstance(max_queue_size, int) or not 1 <= max_queue_size <= 4096:
            raise ValueError("max_queue_size must be an integer from 1 to 4096")

        selected_names = None if names is None else frozenset(names)
        if selected_names is not None and any(not isinstance(item, str) or not item for item in selected_names):
            raise ValueError("Subscriber event names must be non-empty strings")

        import uuid
        token = uuid.uuid4().hex
        with self._lock:
            self._subscribers[token] = {
                "queue": queue.Queue(maxsize=max_queue_size),
                "names": selected_names,
                "dropped": 0,
            }
        return token

    def unsubscribe(self, token: str) -> bool:
        """
        Unsubscribe from an event.

        Args:
            token: The token of the subscriber.
        
        Returns:
            True if the subscriber was found and removed, False otherwise.
        """
        with self._lock:
            return self._subscribers.pop(token, None) is not None

    def receive(self, token: str, limit: int = 100) -> list[dict[str, Any]]:
        """
        Receive events from a subscriber.

        Args:
            token: The token of the subscriber.
            limit: The maximum number of events to receive.
        
        Returns:
            The events received from the subscriber.
        """
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer from 1 to 1000")
        with self._lock:
            subscriber = self._subscribers.get(token)
            if subscriber is None:
                raise KeyError("Unknown event subscriber")
            event_queue = subscriber["queue"]
        events = []
        for _ in range(limit):
            try:
                events.append(event_queue.get_nowait())
            except queue.Empty:
                break
        return events

    def history(self, *, after_id: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """
        Get the event history.

        Args:
            after_id: The ID of the event after which to get the history.
            limit: The maximum number of events to get.
        
        Returns:
            The event history.
        """
        if isinstance(after_id, bool) or not isinstance(after_id, int) or after_id < 0:
            raise ValueError("after_id must be a non-negative integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer from 1 to 500")

        with self._lock:
            return [
                copy.deepcopy(event) for event in self._history
                if event["id"] > after_id
            ][:limit]

    def stats(self) -> dict[str, Any]:
        """
        Get the event bus statistics.

        Returns:
            The event bus statistics.
        """
        with self._lock:
            return {
                "history_size": len(self._history),
                "history_capacity": self._history.maxlen,
                "last_event_id": self._sequence,
                "subscribers": len(self._subscribers),
                "dropped_by_subscriber": {
                    token: item["dropped"] for token, item in self._subscribers.items()
                },
            }
