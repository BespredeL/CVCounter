# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Thread and process runners for extensions."""
from __future__ import annotations
import importlib
import multiprocessing
import queue
import threading
import traceback
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any
from system.extensions.contracts import ExecutionMode, ExtensionContext
from system.extensions.runtime.host_client import HostClient

_HOST_REQUEST_QUEUE_SIZE = 64
_HOST_RESPONSE_QUEUE_SIZE = 64
_HOST_EVENT_QUEUE_SIZE = 256


def _resolve_factory(entrypoint: str) -> Callable[[], Any]:
    """
    Resolve a factory from an entrypoint.

    Args:
        entrypoint: The entrypoint to resolve.

    Returns:
        The factory.
    """
    module_path, separator, attribute = entrypoint.partition(":")
    if not separator:
        raise ValueError(f"Invalid extension entrypoint: {entrypoint}")

    extension = importlib.import_module(module_path)
    factory = getattr(extension, attribute)
    if not callable(factory):
        raise TypeError(f"Extension entrypoint '{entrypoint}' is not callable")

    return factory


def _emit_event(event_queue: Any, payload: dict[str, Any]) -> None:
    """
    Publish without allowing a noisy extension to block its own worker indefinitely.

    Args:
        event_queue: The event queue to publish to.
        payload: The payload to publish.

    Returns:
        None
    """
    try:
        event_queue.put_nowait(payload)
    except (queue.Full, OSError, ValueError):
        pass


def _context_data(context: ExtensionContext) -> dict[str, Any]:
    """
    Get the context data.

    Args:
        context: The context.

    Returns:
        The context data.
    """
    return {
        "extension_id": context.extension_id,
        "config": dict(context.config),
        "data_dir": context.data_dir,
        "app_version": context.app_version,
        "camera_settings": {
            key: dict(value) for key, value in context.camera_settings.items()
        }
    }


def _drain_queue(event_queue: Any) -> list[dict[str, Any]]:
    """
    Drain a queue.

    Args:
        event_queue: The event queue to drain.

    Returns:
        The events.
    """
    events: list[dict[str, Any]] = []
    while True:
        try:
            events.append(event_queue.get_nowait())
        except (queue.Empty, EOFError, OSError, ValueError):
            break
    return events


def _drain_messages(message_queue: Any, *, limit: int = 100) -> list[dict[str, Any]]:
    """
    Drain up to ``limit`` dictionary messages from a thread or process queue.

    Args:
        message_queue: Queue to drain.
        limit: Maximum number of messages.

    Returns:
        List of message dictionaries.
    """
    if message_queue is None:
        return []
    messages: list[dict[str, Any]] = []
    for _ in range(max(1, int(limit))):
        try:
            message = message_queue.get_nowait()
        except (queue.Empty, EOFError, OSError, ValueError):
            break
        if isinstance(message, dict):
            messages.append(message)
    return messages


def _put_nowait_safely(target: Any, message: dict[str, Any]) -> bool:
    """
    Put a message into a queue without blocking or raising.

    Args:
        target: Queue to write to.
        message: Message dictionary.

    Returns:
        True when the message was queued.
    """
    if target is None:
        return False
    try:
        target.put_nowait(message)
        return True
    except (queue.Full, EOFError, OSError, ValueError, AttributeError):
        return False


def _execute_extension(
        entrypoint: str,
        context_data: dict[str, Any],
        stop_event: Any,
        event_queue: Any,
        frame_queue: Any = None,
        host_queues: dict[str, Any] | None = None,
) -> None:
    """
    Import and execute an extension inside its selected execution boundary.

    Args:
        entrypoint: The entrypoint to import.
        context_data: The context data to pass to the extension.
        stop_event: The stop event to pass to the extension.
        event_queue: The event queue to pass to the extension.
        frame_queue: The frame queue to pass to the extension.
        host_queues: Optional queues used by the Extension Host API client.

    Returns:
        None
    """
    instance = None
    emit = lambda payload: _emit_event(event_queue, payload)
    host = None
    if host_queues:
        host = HostClient(
            request_queue=host_queues["requests"],
            response_queue=host_queues["responses"],
            push_queue=host_queues.get("events"),
            log_sink=emit,
        )
    try:
        factory = _resolve_factory(entrypoint)
        instance = factory()
        context = ExtensionContext(**context_data, frames=frame_queue, host=host)
        initialize = getattr(instance, "initialize", None)
        if callable(initialize):
            initialize(context)
        emit({"type": "lifecycle", "status": "running"})
        run = getattr(instance, "run", None)
        if not callable(run):
            raise TypeError(f"Extension '{context.extension_id}' must implement run(stop_event, emit)")
        run(stop_event, emit)
        emit({"type": "lifecycle", "status": "stopped"})
    except BaseException as exc:
        try:
            emit({
                "type": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc()
            })
        except Exception:
            pass
    finally:
        if instance is not None:
            for method_name in ("stop", "shutdown"):
                method = getattr(instance, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception:
                        try:
                            emit({
                                "type": "warning",
                                "error": f"{method_name}() failed: {traceback.format_exc()}"
                            })
                        except Exception:
                            pass


class ExtensionRunner(ABC):
    mode: ExecutionMode
    _host_requests: Any = None
    _host_responses: Any = None
    _host_events: Any = None

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self, timeout: float = 5.0) -> bool: ...

    @abstractmethod
    def is_alive(self) -> bool: ...

    @abstractmethod
    def poll_events(self) -> list[dict[str, Any]]: ...

    def poll_host_requests(self, limit: int = 32) -> list[dict[str, Any]]:
        """
        Drain host API requests sent by the extension worker.

        Args:
            limit: Maximum number of requests to drain.

        Returns:
            List of request messages.
        """
        return _drain_messages(self._host_requests, limit=limit)

    def send_host_response(self, message: dict[str, Any]) -> bool:
        """
        Send a correlated response back to the worker.

        Args:
            message: Response message with ``id``, ``ok`` and result/error.

        Returns:
            True when the response was queued.
        """
        return _put_nowait_safely(self._host_responses, message)

    def push_host_event(self, event: dict[str, Any]) -> bool:
        """
        Push an EventBus event to the worker subscription queue.

        Args:
            event: Event dictionary.

        Returns:
            True when the event was queued.
        """
        return _put_nowait_safely(self._host_events, event)

    def close(self) -> None:
        """
        Release runner-owned resources after events have been drained.

        Returns:
            None
        """
        return


class ThreadExtensionRunner(ExtensionRunner):
    """Cooperative runner for lightweight, non-blocking extension workloads."""
    mode = ExecutionMode.THREAD

    def __init__(self, entrypoint: str, context: ExtensionContext, frame_queue: Any = None) -> None:
        """
        Initialize the thread extension runner.

        Args:
            entrypoint: The entrypoint to import.
            context: The context to pass to the extension.
            frame_queue: The frame queue to pass to the extension.

        Returns:
            None
        """
        self._frame_queue = frame_queue
        self._stop_event = threading.Event()
        self._events: queue.Queue = queue.Queue(maxsize=256)
        self._host_requests = queue.Queue(maxsize=_HOST_REQUEST_QUEUE_SIZE)
        self._host_responses = queue.Queue(maxsize=_HOST_RESPONSE_QUEUE_SIZE)
        self._host_events = queue.Queue(maxsize=_HOST_EVENT_QUEUE_SIZE)
        host_queues = {
            "requests": self._host_requests,
            "responses": self._host_responses,
            "events": self._host_events,
        }
        self._thread = threading.Thread(
            target=_execute_extension,
            args=(
                entrypoint, _context_data(context), self._stop_event, self._events,
                self._frame_queue, host_queues,
            ),
            name=f"extension-{context.extension_id}", daemon=True
        )

    def start(self) -> None:
        """
        Start the thread extension runner.

        Returns:
            None
        """
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> bool:
        """
        Stop the thread extension runner.

        Args:
            timeout: The timeout to wait for the thread to stop.

        Returns:
            True if the thread was stopped, False otherwise.
        """
        self._stop_event.set()
        self._thread.join(max(0.0, timeout))
        return not self._thread.is_alive()

    def is_alive(self) -> bool:
        """
        Check if the thread extension runner is alive.

        Returns:
            True if the thread extension runner is alive, False otherwise.
        """
        return self._thread.is_alive()

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the thread extension runner.

        Returns:
            The events.
        """
        return _drain_queue(self._events)


class ProcessExtensionRunner(ExtensionRunner):
    """Spawn-isolated runner for CPU/GPU-heavy or potentially blocking workloads."""
    mode = ExecutionMode.PROCESS

    def __init__(self, entrypoint: str, context: ExtensionContext, frame_queue: Any = None) -> None:
        """
        Initialize the process extension runner.

        Args:
            entrypoint: The entrypoint to import.
            context: The context to pass to the extension.
            frame_queue: The frame queue to pass to the extension.

        Returns:
            None
        """
        self._frame_queue = frame_queue
        self._mp = multiprocessing.get_context("spawn")
        self._stop_event = self._mp.Event()
        self._events = self._mp.Queue(maxsize=256)
        self._host_requests = self._mp.Queue(maxsize=_HOST_REQUEST_QUEUE_SIZE)
        self._host_responses = self._mp.Queue(maxsize=_HOST_RESPONSE_QUEUE_SIZE)
        self._host_events = self._mp.Queue(maxsize=_HOST_EVENT_QUEUE_SIZE)
        host_queues = {
            "requests": self._host_requests,
            "responses": self._host_responses,
            "events": self._host_events,
        }
        self._process = self._mp.Process(
            target=_execute_extension,
            args=(
                entrypoint, _context_data(context), self._stop_event, self._events,
                self._frame_queue, host_queues,
            ),
            name=f"extension-{context.extension_id}", daemon=True
        )

    def start(self) -> None:
        """
        Start the process extension runner.

        Returns:
            None
        """
        self._process.start()

    def stop(self, timeout: float = 5.0) -> bool:
        """
        Stop the process extension runner.

        Args:
            timeout: The timeout to wait for the process to stop.

        Returns:
            True if the process was stopped, False otherwise.
        """
        self._stop_event.set()
        self._process.join(max(0.0, timeout))
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(1.0)
        if self._process.is_alive():
            kill = getattr(self._process, "kill", None)
            if callable(kill):
                kill()
                self._process.join(1.0)
        stopped = not self._process.is_alive()
        return stopped

    def close(self) -> None:
        """
        Close the process extension runner.

        Returns:
            None
        """
        for host_queue in (self._host_requests, self._host_responses, self._host_events):
            try:
                host_queue.close()
                host_queue.cancel_join_thread()
            except Exception:
                pass
        try:
            self._events.close()
            self._events.cancel_join_thread()
        except Exception:
            pass

    def is_alive(self) -> bool:
        """
        Check if the process extension runner is alive.

        Returns:
            True if the process extension runner is alive, False otherwise.
        """
        return self._process.is_alive()

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the process extension runner.

        Returns:
            The events.
        """
        return _drain_queue(self._events)
