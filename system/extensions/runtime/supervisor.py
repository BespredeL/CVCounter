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
        self._runners: dict[str, Any] = {}
        self._worker_groups: dict[str, list[str]] = {}
        self._worker_owner: dict[str, str] = {}
        self._statuses: dict[str, ExtensionStatus] = {}
        self._last_errors: dict[str, str] = {}
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []

    def _keys_for_locked(self, extension_id: str) -> list[str]:
        group = self._worker_groups.get(extension_id)
        if group:
            return list(group)
        if extension_id in self._runners:
            return [extension_id]
        return []

    def start(
            self,
            descriptor: ExtensionDescriptor,
            context: ExtensionContext,
            *,
            execution: ExecutionMode | str | None = None,
            frame_queue: Any = None,
            worker_id: str | None = None,
    ) -> None:
        """
        Start an extension worker.

        Args:
            descriptor: The extension descriptor.
            context: The extension context.
            execution: The execution mode.
            frame_queue: The frame queue.
            worker_id: Optional worker key when running multiple sharded workers
                for the same extension.
        
        Returns:
            None
        """
        extension_id = descriptor.manifest.id
        runner_key = str(worker_id) if worker_id else extension_id
        with self._lock:
            current = self._runners.get(runner_key)
            if current is not None and current.is_alive():
                raise RuntimeError(f"Extension '{extension_id}' is already running")
            if current is not None:
                current.stop(timeout=0.0)
                self._events.extend(
                    {"extension_id": extension_id, "worker_id": runner_key, **event}
                    for event in current.poll_events()
                )
                current.close()
                self._runners.pop(runner_key, None)
            selected = resolve_execution_mode(execution, descriptor.manifest.execution)
            runner_type = ThreadExtensionRunner if selected is ExecutionMode.THREAD else ProcessExtensionRunner
            runner = runner_type(descriptor.manifest.entrypoint, context, frame_queue=frame_queue)
            self._statuses[extension_id] = ExtensionStatus.STARTING
            self._runners[runner_key] = runner
            self._worker_owner[runner_key] = extension_id
            if worker_id:
                group = self._worker_groups.setdefault(extension_id, [])
                if runner_key not in group:
                    group.append(runner_key)
            try:
                runner.start()
            except Exception as exc:
                self._statuses[extension_id] = ExtensionStatus.FAILED
                self._runners.pop(runner_key, None)
                self._worker_owner.pop(runner_key, None)
                if worker_id and extension_id in self._worker_groups:
                    self._worker_groups[extension_id] = [
                        k for k in self._worker_groups[extension_id] if k != runner_key
                    ]
                    if not self._worker_groups[extension_id]:
                        self._worker_groups.pop(extension_id, None)
                try:
                    from system.utils.telemetry import get_telemetry
                    get_telemetry().track('extension_event', {
                        'extension_id': extension_id,
                        'action': 'start_failed',
                        'error_type': type(exc).__name__,
                    })
                except Exception:
                    pass
                raise

    def stop(self, extension_id: str, timeout: float = 5.0) -> bool:
        """
        Stop an extension (including all workers in a multi-worker group).

        Args:
            extension_id: The extension ID.
            timeout: The timeout to wait for the extension to stop.
        
        Returns:
            True if all workers stopped, False otherwise.
        """
        with self._lock:
            keys = self._keys_for_locked(extension_id)
            if not keys:
                self._statuses[extension_id] = ExtensionStatus.STOPPED
                return True
            runners = [(key, self._runners[key]) for key in keys if key in self._runners]
            self._statuses[extension_id] = ExtensionStatus.STOPPING

        all_stopped = True
        per_worker_timeout = max(0.0, float(timeout))
        for key, runner in runners:
            stopped = runner.stop(timeout=per_worker_timeout)
            all_stopped = all_stopped and stopped
            with self._lock:
                self._events.extend(
                    {"extension_id": extension_id, "worker_id": key, **event}
                    for event in runner.poll_events()
                )
                if stopped:
                    self._runners.pop(key, None)
                    self._worker_owner.pop(key, None)
                    runner.close()

        with self._lock:
            remaining = [k for k in self._worker_groups.get(extension_id, []) if k in self._runners]
            if remaining:
                self._worker_groups[extension_id] = remaining
            else:
                self._worker_groups.pop(extension_id, None)
            self._statuses[extension_id] = ExtensionStatus.STOPPED if all_stopped else ExtensionStatus.FAILED
        return all_stopped

    def _collect_runner_events_locked(self, target: list[dict[str, Any]]) -> None:
        """
        Drain runner events into target and refresh lifecycle statuses.

        Args:
            target: The target list.

        Returns:
            None
        """
        alive_by_ext: dict[str, bool] = {}
        for runner_key, runner in list(self._runners.items()):
            extension_id = self._worker_owner.get(runner_key, runner_key)
            for event in runner.poll_events():
                payload = {"extension_id": extension_id, **event}
                if runner_key != extension_id:
                    payload["worker_id"] = runner_key
                target.append(payload)
                if event.get("type") == "error":
                    self._statuses[extension_id] = ExtensionStatus.FAILED
                    message = event.get("error") or event.get("message") or "Extension failed"
                    self._last_errors[extension_id] = str(message)[:500]
                    try:
                        from system.utils.telemetry import get_telemetry
                        get_telemetry().track('extension_event', {
                            'extension_id': extension_id,
                            'action': 'crashed',
                            'error_type': str(event.get('error_type') or 'ExtensionError')[:80],
                        })
                    except Exception:
                        pass
                elif event.get("type") == "lifecycle" and event.get("status") == "running":
                    self._statuses[extension_id] = ExtensionStatus.RUNNING
                    self._last_errors.pop(extension_id, None)
            if runner.is_alive():
                alive_by_ext[extension_id] = True
            else:
                alive_by_ext.setdefault(extension_id, False)

        for extension_id, any_alive in alive_by_ext.items():
            if not any_alive and self._statuses.get(extension_id) not in (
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
            return [
                (self._worker_owner.get(key, key), runner)
                for key, runner in self._runners.items()
            ]

    def worker_keys(self, extension_id: str) -> list[str]:
        """Return active worker keys tracked for one extension."""
        with self._lock:
            return self._keys_for_locked(extension_id)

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
        Check if an extension (any of its workers) is running.

        Args:
            extension_id: The extension ID.

        Returns:
            True if at least one worker is alive, False otherwise.
        """
        with self._lock:
            keys = self._keys_for_locked(extension_id)
            return any(bool(self._runners.get(key) and self._runners[key].is_alive()) for key in keys)

    def shutdown(self, timeout: float = 5.0) -> dict[str, bool]:
        """
        Shutdown the extension supervisor.

        Args:
            timeout: The timeout to wait for the extensions to shutdown.

        Returns:
            The statuses of the extensions.
        """
        with self._lock:
            extension_ids = list({self._worker_owner.get(key, key) for key in self._runners})
        return {extension_id: self.stop(extension_id, timeout=timeout) for extension_id in extension_ids}
