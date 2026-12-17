# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Thread and process runners for extension modules."""
from __future__ import annotations
import importlib
import multiprocessing
import queue
import threading
import traceback
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any
from system.modules.contracts import ExecutionMode, ModuleContext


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
        raise ValueError(f"Invalid module entrypoint: {entrypoint}")

    module = importlib.import_module(module_path)
    factory = getattr(module, attribute)
    if not callable(factory):
        raise TypeError(f"Module entrypoint '{entrypoint}' is not callable")

    return factory


def _emit_event(event_queue: Any, payload: dict[str, Any]) -> None:
    """
    Publish without allowing a noisy module to block its own worker indefinitely.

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


def _execute_module(
        entrypoint: str,
        context_data: dict[str, Any],
        stop_event: Any,
        event_queue: Any,
        frame_queue: Any = None
) -> None:
    """
    Import and execute a module inside its selected execution boundary.

    Args:
        entrypoint: The entrypoint to import.
        context_data: The context data to pass to the module.
        stop_event: The stop event to pass to the module.
        event_queue: The event queue to pass to the module.
        frame_queue: The frame queue to pass to the module.

    Returns:
        None
    """
    instance = None
    emit = lambda payload: _emit_event(event_queue, payload)
    try:
        factory = _resolve_factory(entrypoint)
        instance = factory()
        context = ModuleContext(**context_data, frames=frame_queue)
        initialize = getattr(instance, "initialize", None)
        if callable(initialize):
            initialize(context)
        emit({"type": "lifecycle", "status": "running"})
        run = getattr(instance, "run", None)
        if not callable(run):
            raise TypeError(f"Module '{context.module_id}' must implement run(stop_event, emit)")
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


class ModuleRunner(ABC):
    mode: ExecutionMode

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self, timeout: float = 5.0) -> bool: ...

    @abstractmethod
    def is_alive(self) -> bool: ...

    @abstractmethod
    def poll_events(self) -> list[dict[str, Any]]: ...

    def close(self) -> None:
        """
        Release runner-owned resources after events have been drained.

        Returns:
            None
        """
        return


def _context_data(context: ModuleContext) -> dict[str, Any]:
    """
    Get the context data.

    Args:
        context: The context.

    Returns:
        The context data.
    """
    return {
        "module_id": context.module_id,
        "config": dict(context.config),
        "data_dir": context.data_dir,
        "app_version": context.app_version,
        "camera_settings": {
            key: dict(value) for key, value in context.camera_settings.items()
        }
    }


class ThreadModuleRunner(ModuleRunner):
    """Cooperative runner for lightweight, non-blocking module workloads."""
    mode = ExecutionMode.THREAD

    def __init__(self, entrypoint: str, context: ModuleContext, frame_queue: Any = None) -> None:
        """
        Initialize the thread module runner.

        Args:
            entrypoint: The entrypoint to import.
            context: The context to pass to the module.
            frame_queue: The frame queue to pass to the module.

        Returns:
            None
        """
        self._frame_queue = frame_queue
        self._stop_event = threading.Event()
        self._events: queue.Queue = queue.Queue(maxsize=256)
        self._thread = threading.Thread(
            target=_execute_module,
            args=(entrypoint, _context_data(context), self._stop_event, self._events, self._frame_queue),
            name=f"module-{context.module_id}", daemon=True
        )

    def start(self) -> None:
        """
        Start the thread module runner.

        Returns:
            None
        """
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> bool:
        """
        Stop the thread module runner.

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
        Check if the thread module runner is alive.

        Returns:
            True if the thread module runner is alive, False otherwise.
        """
        return self._thread.is_alive()

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the thread module runner.

        Returns:
            The events.
        """
        return _drain_queue(self._events)


class ProcessModuleRunner(ModuleRunner):
    """Spawn-isolated runner for CPU/GPU-heavy or potentially blocking workloads."""
    mode = ExecutionMode.PROCESS

    def __init__(self, entrypoint: str, context: ModuleContext, frame_queue: Any = None) -> None:
        """
        Initialize the process module runner.

        Args:
            entrypoint: The entrypoint to import.
            context: The context to pass to the module.
            frame_queue: The frame queue to pass to the module.
        """
        self._frame_queue = frame_queue
        self._mp = multiprocessing.get_context("spawn")
        self._stop_event = self._mp.Event()
        self._events = self._mp.Queue(maxsize=256)
        self._process = self._mp.Process(
            target=_execute_module,
            args=(entrypoint, _context_data(context), self._stop_event, self._events, self._frame_queue),
            name=f"module-{context.module_id}", daemon=True
        )

    def start(self) -> None:
        """
        Start the process module runner.

        Returns:
            None
        """
        self._process.start()

    def stop(self, timeout: float = 5.0) -> bool:
        """
        Stop the process module runner.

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
        Close the process module runner.

        Returns:
            None
        """
        try:
            self._events.close()
            self._events.cancel_join_thread()
        except Exception:
            pass

    def is_alive(self) -> bool:
        """
        Check if the process module runner is alive.

        Returns:
            True if the process module runner is alive, False otherwise.
        """
        return self._process.is_alive()

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the process module runner.

        Returns:
            The events.
        """
        return _drain_queue(self._events)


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
