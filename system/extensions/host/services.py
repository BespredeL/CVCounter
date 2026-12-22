# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Capability-checked host methods callable from extension workers."""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from system.extensions.manager import ExtensionManager

_STORAGE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_EVENT_PATTERN_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*(\.\*)?$")
_MAX_STORAGE_BYTES = 256 * 1024
_MAX_SUBSCRIPTIONS = 64


class HostServiceError(RuntimeError):
    """Raised when a worker host call is invalid or not permitted."""


class ExtensionHostServices:
    """
    Dispatch table for the Extension Host API.

    Every host method maps to an optional capability that must be declared in
    the extension manifest. Capabilities are guardrails for trusted extension
    code, not a sandbox.
    """

    _METHODS: dict[str, tuple[str | None, str]] = {
        "info": (None, "_info"),
        "config.get": (None, "_config_get"),
        "storage.get": ("storage", "_storage_get"),
        "storage.set": ("storage", "_storage_set"),
        "storage.delete": ("storage", "_storage_delete"),
        "events.subscribe": ("events:subscribe", "_events_subscribe"),
        "events.unsubscribe": ("events:subscribe", "_events_unsubscribe"),
    }

    def __init__(self, manager: ExtensionManager) -> None:
        """
        Initialize host services.

        Args:
            manager: The owning ExtensionManager.
        """
        self._manager = manager

    def dispatch(self, extension_id: str, method: Any, params: Any = None) -> Any:
        """
        Execute a host method on behalf of an extension worker.

        Args:
            extension_id: Calling extension ID.
            method: Host method name.
            params: Method parameters mapping.

        Returns:
            JSON-serializable result of the method.

        Raises:
            HostServiceError: When the method is unknown, malformed, or lacks a capability.
        """
        if not isinstance(method, str) or method not in self._METHODS:
            raise HostServiceError(f"Unknown host method: {method!r}")
        if params is not None and not isinstance(params, Mapping):
            raise HostServiceError(f"Host method '{method}' expects an object of parameters")
        descriptor = self._manager.get(extension_id)
        if descriptor is None:
            raise HostServiceError(f"Unknown extension '{extension_id}'")
        capability, handler_name = self._METHODS[method]
        if capability and capability not in descriptor.manifest.capabilities:
            raise HostServiceError(f"Capability '{capability}' is required for host method '{method}'")
        handler = getattr(self, handler_name)
        return handler(extension_id, descriptor, dict(params or {}))

    def _info(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Return extension-scoped environment information.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Extension-scoped environment information.
        """
        return {
            "extension_id": extension_id,
            "app_version": self._manager.current_app_version(),
            "data_dir": self._manager.extension_data_dir(extension_id),
            "capabilities": list(descriptor.manifest.capabilities),
        }

    def _config_get(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Return the latest resolved settings for the calling extension.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Latest resolved settings for the calling extension.
        """
        settings, camera_settings = self._manager.runtime_settings(extension_id)
        return {"config": settings, "camera_settings": camera_settings}

    def _storage_path(self, extension_id: str, key: Any) -> tuple[str, str]:
        """
        Validate a storage key and return its directory and file path.

        Args:
            extension_id: Calling extension ID.
            key: Storage key.

        Returns:
            tuple: Directory and file path.
        """
        if not isinstance(key, str) or not _STORAGE_KEY_RE.fullmatch(key):
            raise HostServiceError("Storage key must match ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
        data_dir = self._manager.extension_data_dir(extension_id)
        kv_dir = os.path.join(data_dir, "kv")
        path = os.path.realpath(os.path.join(kv_dir, f"{key}.json"))
        if os.path.commonpath([os.path.realpath(kv_dir), path]) != os.path.realpath(kv_dir):
            raise HostServiceError("Storage key resolves outside the extension data directory")
        return kv_dir, path

    def _storage_get(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> Any:
        """
        Read one JSON value from the extension storage.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.
        
        Returns:
            Any: JSON-serializable value.
        """
        _, path = self._storage_path(extension_id, params.get("key"))
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as stream:
                return json.load(stream)
        except (OSError, ValueError) as exc:
            raise HostServiceError(f"Cannot read stored value: {exc}") from exc

    def _storage_set(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Atomically persist one JSON value in the extension storage.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Result of the operation.
        """
        kv_dir, path = self._storage_path(extension_id, params.get("key"))
        value = params.get("value")
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise HostServiceError(f"Stored value must be JSON-serializable: {exc}") from exc
        if len(encoded) > _MAX_STORAGE_BYTES:
            raise HostServiceError(f"Stored value exceeds {_MAX_STORAGE_BYTES} bytes")
        try:
            os.makedirs(kv_dir, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(prefix=".tmp-", dir=kv_dir)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encoded)
                os.replace(temp_path, path)
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
        except OSError as exc:
            raise HostServiceError(f"Cannot store value: {exc}") from exc
        return {"stored": True}

    def _storage_delete(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Delete one stored value and report whether it existed.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Result of the operation.
        """
        _, path = self._storage_path(extension_id, params.get("key"))
        try:
            os.unlink(path)
            return {"deleted": True}
        except FileNotFoundError:
            return {"deleted": False}
        except OSError as exc:
            raise HostServiceError(f"Cannot delete stored value: {exc}") from exc

    def _events_subscribe(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Register EventBus subscriptions for the calling worker.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Result of the operation.
        """
        names = params.get("names")
        if not isinstance(names, list) or not all(isinstance(item, str) for item in names):
            raise HostServiceError("Subscription names must be a list of strings")
        if len(names) > _MAX_SUBSCRIPTIONS:
            raise HostServiceError(f"At most {_MAX_SUBSCRIPTIONS} subscription patterns are allowed")
        for name in names:
            if not _EVENT_PATTERN_RE.fullmatch(name):
                raise HostServiceError(
                    f"Invalid subscription pattern '{name}'. Use dot-separated event names "
                    f"with an optional trailing '.*' wildcard"
                )
        subscribed = self._manager.set_host_subscription(extension_id, names)
        return {"names": subscribed}

    def _events_unsubscribe(self, extension_id: str, descriptor: Any, params: dict[str, Any]) -> dict[str, Any]:
        """
        Remove all EventBus subscriptions for the calling worker.

        Args:
            extension_id: Calling extension ID.
            descriptor: Extension descriptor.
            params: Method parameters mapping.

        Returns:
            dict: Result of the operation.
        """
        self._manager.set_host_subscription(extension_id, [])
        return {"names": []}
