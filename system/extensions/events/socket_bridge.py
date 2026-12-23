# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Forward counter-related extension events from the EventBus to Socket.IO clients."""
from __future__ import annotations

import threading
from typing import Any

from system.utils.logger import Logger


class ExtensionEventBridge:
    """
    Poll extension workers and broadcast counter-related events over Socket.IO.

    Extension workers publish events into the bounded EventBus history. This bridge
    continuously drains the supervisor queues so the UI receives recognition and
    other counter-field events in real time without HTTP polling.
    """

    def __init__(
            self,
            manager: Any,
            socketio: Any,
            *,
            event_name: str = "extension_event",
            interval: float = 0.1,
    ) -> None:
        """
        Initialize the extension event bridge.

        Args:
            manager: The ExtensionManager instance.
            socketio: The SocketIO instance.
            event_name: The Socket.IO event name used for broadcasting.
            interval: Delay between supervisor polls in seconds.

        Returns:
            None
        """
        self._manager = manager
        self._socketio = socketio
        self._event_name = event_name
        self._interval = max(0.02, float(interval))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._token: str | None = None
        self._lock = threading.Lock()
        self._logger = Logger()
        self._poll_error_logged = False
        self._emit_error_logged = False

    def start(self) -> None:
        """
        Start the background event bridge thread.

        Returns:
            None
        """
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._token = self._manager.event_bus.subscribe(max_queue_size=1024)
            self._thread = threading.Thread(
                target=self._run,
                args=(self._token,),
                name="ExtensionEventBridge",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """
        Stop the background event bridge thread.

        Args:
            timeout: Maximum seconds to wait for the thread to finish.

        Returns:
            None
        """
        with self._lock:
            thread = self._thread
            self._thread = None
            self._stop_event.set()
        if thread is not None:
            thread.join(max(0.0, timeout))
        with self._lock:
            token = self._token
            self._token = None
        if token is not None:
            try:
                self._manager.event_bus.unsubscribe(token)
            except Exception:
                pass

    def _run(self, token: str) -> None:
        """
        Poll extension events and forward relevant ones to Socket.IO.

        Args:
            token: The EventBus subscriber token.

        Returns:
            None
        """
        try:
            while not self._stop_event.is_set():
                try:
                    self._manager.poll_events()
                    self._poll_error_logged = False
                except Exception as exc:
                    if not self._poll_error_logged:
                        self._logger.warning(f"Extension event bridge poll failed: {exc}")
                        self._poll_error_logged = True

                while not self._stop_event.is_set():
                    try:
                        events = self._manager.event_bus.receive(token, limit=500)
                    except KeyError:
                        return
                    if not events:
                        break
                    for event in events:
                        self._emit(event)
                    if len(events) < 500:
                        break

                self._stop_event.wait(self._interval)
        finally:
            try:
                self._manager.event_bus.unsubscribe(token)
            except Exception:
                pass

    def _emit(self, event: dict[str, Any]) -> None:
        """
        Emit one event when it targets a declared counter field.

        Args:
            event: The EventBus event dictionary.

        Returns:
            None
        """
        if not self._is_counter_event(event):
            return
        try:
            self._socketio.emit(self._event_name, event)
            self._emit_error_logged = False
        except Exception as exc:
            if not self._emit_error_logged:
                self._logger.warning(f"Extension event bridge emit failed: {exc}")
                self._emit_error_logged = True

    def _is_counter_event(self, event: dict[str, Any]) -> bool:
        """
        Check whether an event should be forwarded to Socket.IO clients.

        Forwards:
        - ``extension.lifecycle`` events for live status updates.
        - Events opted in via ``contributes.ui.live_events: true``.
        - Events matching an operator-editable counter field for their camera.
        """
        if not isinstance(event, dict):
            return False
        event_name = event.get("name")
        if not isinstance(event_name, str) or not event_name:
            return False
        try:
            live_names = self._manager.live_event_names()
        except Exception:
            live_names = {"extension.lifecycle"}
        if event_name in live_names:
            return True
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return False
        camera_id = payload.get("camera_id")
        if not isinstance(camera_id, str) or not camera_id:
            return False
        try:
            declarations = self._manager.counter_data_fields(camera_id)
        except Exception:
            return False
        return any(declaration.get("event") == event_name for declaration in declarations)
