# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Lifecycle supervision and failure isolation for extension runners."""
from __future__ import annotations

import threading
from typing import Any
from system.extensions.contracts import ExecutionMode, ExtensionContext, ExtensionStatus
from system.extensions.registry import ExtensionDescriptor
from system.extensions.runtime.runners import ProcessExtensionRunner, ThreadExtensionRunner


def resolve_execution_mode(
        execution: ExecutionMode | str | None,
        default: ExecutionMode = ExecutionMode.AUTO,
) -> ExecutionMode:
    """
    Resolve an explicit or manifest execution mode, defaulting AUTO to PROCESS.

    Args:
        execution: The execution mode to resolve.
        default: The default execution mode.

    Returns:
        The resolved execution mode.
    """
    selected = ExecutionMode(execution or default)
    return ExecutionMode.PROCESS if selected is ExecutionMode.AUTO else selected


class ExtensionSupervisor:
    """Starts, stops, observes, and cleans up extension runners."""

    def __init__(self) -> None:
        """
        Initialize the extension supervisor.

        Returns:
            None
        """
        self._runners = {}
        self._statuses: dict[str, ExtensionStatus] = {}
        self._last_errors: dict[str, str] = {}
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []

    def start(
            self,
            descriptor: ExtensionDescriptor,
            context: ExtensionContext,
            *,
            execution: ExecutionMode | str | None = None,
            frame_queue: Any = None
    ) -> None:
        """
        Start an extension.

        Args:
            descriptor: The extension descriptor.
            context: The extension context.
            *: Keyword arguments.
            execution: The execution mode.
            frame_queue: The frame queue.
        
        Returns:
            None
        """
        extension_id = descriptor.manifest.id
        with self._lock:
            current = self._runners.get(extension_id)
            if current is not None and current.is_alive():
                raise RuntimeError(f"Extension '{extension_id}' is already running")
            if current is not None:
                current.stop(timeout=0.0)
                self._events.extend({"extension_id": extension_id, **event} for event in current.poll_events())
                current.close()
                self._runners.pop(extension_id, None)
            selected = resolve_execution_mode(execution, descriptor.manifest.execution)
            runner_type = ThreadExtensionRunner if selected is ExecutionMode.THREAD else ProcessExtensionRunner
            runner = runner_type(descriptor.manifest.entrypoint, context, frame_queue=frame_queue)
            self._statuses[extension_id] = ExtensionStatus.STARTING
            self._runners[extension_id] = runner
            try:
                runner.start()
            except Exception:
                self._statuses[extension_id] = ExtensionStatus.FAILED
                self._runners.pop(extension_id, None)
                raise

    def stop(self, extension_id: str, timeout: float = 5.0) -> bool:
        """
        Stop an extension.

        Args:
            extension_id: The extension ID.
            timeout: The timeout to wait for the extension to stop.
        
        Returns:
            True if the extension was stopped, False otherwise.
        """
        with self._lock:
            runner = self._runners.get(extension_id)
            if runner is None:
                self._statuses[extension_id] = ExtensionStatus.STOPPED
                return True
            self._statuses[extension_id] = ExtensionStatus.STOPPING
        stopped = runner.stop(timeout=timeout)
        with self._lock:
            self._events.extend({"extension_id": extension_id, **event} for event in runner.poll_events())
            self._statuses[extension_id] = ExtensionStatus.STOPPED if stopped else ExtensionStatus.FAILED
            if stopped:
                self._runners.pop(extension_id, None)
                runner.close()
        return stopped

    def _collect_runner_events_locked(self, target: list[dict[str, Any]]) -> None:
        """
        Drain runner events into target and refresh lifecycle statuses.

        Args:
            target: The target list.

        Returns:
            None
        """
        for extension_id, runner in list(self._runners.items()):
            for event in runner.poll_events():
                target.append({"extension_id": extension_id, **event})
                if event.get("type") == "error":
                    self._statuses[extension_id] = ExtensionStatus.FAILED
                    message = event.get("error") or event.get("message") or "Extension failed"
                    self._last_errors[extension_id] = str(message)[:500]
                elif event.get("type") == "lifecycle" and event.get("status") == "running":
                    self._statuses[extension_id] = ExtensionStatus.RUNNING
                    self._last_errors.pop(extension_id, None)
            if not runner.is_alive() and self._statuses.get(extension_id) not in (
                    ExtensionStatus.FAILED, ExtensionStatus.STOPPED
            ):
                self._statuses[extension_id] = ExtensionStatus.STOPPED

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the extension supervisor.

        Returns:
            The events.
        """
        with self._lock:
            result = list(self._events)
            self._events.clear()
            self._collect_runner_events_locked(result)
            return result

    def active_runners(self) -> list[tuple[str, Any]]:
        """
        Return a snapshot of currently tracked runners keyed by extension ID.

        Returns:
            List of ``(extension_id, runner)`` pairs.
        """
        with self._lock:
            return list(self._runners.items())

    def statuses(self) -> dict[str, ExtensionStatus]:
        """
        Get the statuses of the extensions.

        Returns:
            The statuses.
        """
        # Refresh lifecycle state without consuming events intended for the caller.
        with self._lock:
            self._collect_runner_events_locked(self._events)
            return dict(self._statuses)

    def last_errors(self) -> dict[str, str]:
        """
        Return the latest worker error message for each extension that has failed.

        Returns:
            Extension IDs mapped to a short error string.
        """
        with self._lock:
            return dict(self._last_errors)

    def is_running(self, extension_id: str) -> bool:
        """
        Check if an extension is running.

        Args:
            extension_id: The extension ID.

        Returns:
            True if the extension is running, False otherwise.
        """
        with self._lock:
            runner = self._runners.get(extension_id)
            return bool(runner and runner.is_alive())

    def shutdown(self, timeout: float = 5.0) -> dict[str, bool]:
        """
        Shutdown the extension supervisor.

        Args:
            timeout: The timeout to wait for the extensions to shutdown.

        Returns:
            The statuses of the extensions.
        """
        with self._lock:
            extension_ids = list(self._runners)
        return {extension_id: self.stop(extension_id, timeout=timeout) for extension_id in extension_ids}
