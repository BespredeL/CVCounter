# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Lifecycle supervision and failure isolation for module runners."""
from __future__ import annotations

import threading
from typing import Any
from system.modules.contracts import ExecutionMode, ModuleContext, ModuleStatus
from system.modules.registry import ModuleDescriptor
from system.modules.runtime.runners import ProcessModuleRunner, ThreadModuleRunner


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


class ModuleSupervisor:
    """Starts, stops, observes, and cleans up module runners."""

    def __init__(self) -> None:
        """
        Initialize the module supervisor.

        Returns:
            None
        """
        self._runners = {}
        self._statuses: dict[str, ModuleStatus] = {}
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []

    def start(
            self,
            descriptor: ModuleDescriptor,
            context: ModuleContext,
            *,
            execution: ExecutionMode | str | None = None,
            frame_queue: Any = None
    ) -> None:
        """
        Start a module.

        Args:
            descriptor: The module descriptor.
            context: The module context.
            *: Keyword arguments.
            execution: The execution mode.
            frame_queue: The frame queue.
        
        Returns:
            None
        """
        module_id = descriptor.manifest.id
        with self._lock:
            current = self._runners.get(module_id)
            if current is not None and current.is_alive():
                raise RuntimeError(f"Module '{module_id}' is already running")
            if current is not None:
                current.stop(timeout=0.0)
                self._events.extend({"module_id": module_id, **event} for event in current.poll_events())
                current.close()
                self._runners.pop(module_id, None)
            selected = resolve_execution_mode(execution, descriptor.manifest.execution)
            runner_type = ThreadModuleRunner if selected is ExecutionMode.THREAD else ProcessModuleRunner
            runner = runner_type(descriptor.manifest.entrypoint, context, frame_queue=frame_queue)
            self._statuses[module_id] = ModuleStatus.STARTING
            self._runners[module_id] = runner
            try:
                runner.start()
            except Exception:
                self._statuses[module_id] = ModuleStatus.FAILED
                self._runners.pop(module_id, None)
                raise

    def stop(self, module_id: str, timeout: float = 5.0) -> bool:
        """
        Stop a module.

        Args:
            module_id: The module ID.
            timeout: The timeout to wait for the module to stop.
        
        Returns:
            True if the module was stopped, False otherwise.
        """
        with self._lock:
            runner = self._runners.get(module_id)
            if runner is None:
                self._statuses[module_id] = ModuleStatus.STOPPED
                return True
            self._statuses[module_id] = ModuleStatus.STOPPING
        stopped = runner.stop(timeout=timeout)
        with self._lock:
            self._events.extend({"module_id": module_id, **event} for event in runner.poll_events())
            self._statuses[module_id] = ModuleStatus.STOPPED if stopped else ModuleStatus.FAILED
            if stopped:
                self._runners.pop(module_id, None)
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
        for module_id, runner in list(self._runners.items()):
            for event in runner.poll_events():
                target.append({"module_id": module_id, **event})
                if event.get("type") == "error":
                    self._statuses[module_id] = ModuleStatus.FAILED
                elif event.get("type") == "lifecycle" and event.get("status") == "running":
                    self._statuses[module_id] = ModuleStatus.RUNNING
            if not runner.is_alive() and self._statuses.get(module_id) not in (
                    ModuleStatus.FAILED, ModuleStatus.STOPPED
            ):
                self._statuses[module_id] = ModuleStatus.STOPPED

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll events from the module supervisor.

        Returns:
            The events.
        """
        with self._lock:
            result = list(self._events)
            self._events.clear()
            self._collect_runner_events_locked(result)
            return result

    def statuses(self) -> dict[str, ModuleStatus]:
        """
        Get the statuses of the modules.

        Returns:
            The statuses.
        """
        # Refresh lifecycle state without consuming events intended for the caller.
        with self._lock:
            self._collect_runner_events_locked(self._events)
            return dict(self._statuses)

    def is_running(self, module_id: str) -> bool:
        """
        Check if a module is running.

        Args:
            module_id: The module ID.

        Returns:
            True if the module is running, False otherwise.
        """
        with self._lock:
            runner = self._runners.get(module_id)
            return bool(runner and runner.is_alive())

    def shutdown(self, timeout: float = 5.0) -> dict[str, bool]:
        """
        Shutdown the module supervisor.

        Args:
            timeout: The timeout to wait for the modules to shutdown.

        Returns:
            The statuses of the modules.
        """
        with self._lock:
            module_ids = list(self._runners)
        return {module_id: self.stop(module_id, timeout=timeout) for module_id in module_ids}
