# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Application-facing extension catalog and lifecycle facade."""
from __future__ import annotations
import fnmatch
import json
import math
import os
import threading
import time
from collections.abc import Mapping
from typing import Any
from system.extensions.contracts import ExecutionMode, ExtensionContext, ExtensionStatus
from system.extensions.events.bus import EventBus
from system.extensions.host.services import ExtensionHostServices
from system.extensions.registry import ExtensionDescriptor, ExtensionRegistry
from system.extensions.runtime.supervisor import ExtensionSupervisor, resolve_execution_mode
from system.extensions.settings.registry import ExtensionSettingsRegistry
from system.extensions.video.frame_broker import FrameBroker


class ExtensionManager:
    """Owns discovered extension metadata and delegates isolated execution."""

    def __init__(
            self,
            registry: ExtensionRegistry,
            config: Mapping[str, Any] | None = None,
            frame_broker: FrameBroker | None = None,
            *,
            data_root: str | None = None,
            app_version: str | None = None,
    ) -> None:
        """
        Initialize the ExtensionManager.

        Args:
            registry: The extension registry to use.
            config: The configuration to use.
            frame_broker: The frame broker to use.
            data_root: Optional root directory for per-extension data. Defaults
                to ``storage/extensions`` under the project root.
            app_version: Optional application version exposed to workers.
                Defaults to the bundled CVCounter version.

        Returns:
            None
        """
        self.registry = registry
        self._config = config if isinstance(config, Mapping) else {}
        self._data_root = data_root
        self._app_version = app_version
        self._extensions: dict[str, ExtensionDescriptor] = {}
        self._statuses: dict[str, ExtensionStatus] = {}
        self._supervisor = ExtensionSupervisor()
        self.frame_broker = frame_broker or FrameBroker()
        self.settings_registry = ExtensionSettingsRegistry()
        self.event_bus = EventBus()
        self.route_errors: dict[str, str] = {}
        self.model_errors: dict[str, str] = {}
        self.event_handler_errors: dict[str, str] = {}
        self._db_manager: Any = None
        self._registered_models: set[str] = set()
        self._event_handlers: dict[str, list[tuple[str, Any]]] = {}
        self._event_handlers_lock = threading.RLock()
        self._host_services = ExtensionHostServices(self)
        self._host_subscriptions: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._host_lock = threading.RLock()
        self._host_stop = threading.Event()
        self._host_thread: threading.Thread | None = None
        # Server-side counter field values captured from extension events:
        # (extension_id, field_key, camera_id) -> (value, expires_at).
        self._counter_field_values: dict[tuple[str, str, str], tuple[Any, float]] = {}
        self._counter_values_lock = threading.RLock()

    def discover(self) -> dict[str, ExtensionDescriptor]:
        """
        Discover the extensions.

        Returns:
            A dictionary of extension descriptors.
        """
        self._extensions = self.registry.discover()
        self.settings_registry.configure(self._extensions)
        self._sync_statuses()
        return dict(self._extensions)

    def translation_dirs(self) -> dict[str, str | None]:
        """
        Return extension IDs mapped to their shipped language directories.

        Returns:
            A dictionary of extension IDs mapped to their shipped language directories.
        """
        return {
            descriptor.translation_namespace or extension_id: descriptor.translations_dir
            for extension_id, descriptor in self._extensions.items()
            if descriptor.translations_dir
        }

    def configure(self, config: Mapping[str, Any] | None) -> None:
        """
        Configure the ExtensionManager.

        Args:
            config: The configuration to use.

        Returns:
            None
        """
        self._config = config if isinstance(config, Mapping) else {}
        self._sync_statuses()

    def get_settings_ui(
            self,
            config: Mapping[str, Any],
            *,
            camera_id: str | None = None,
            camera_config: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """
        Get the settings UI data.

        Args:
            config: The configuration to use.
            camera_id: The camera ID to use.
            camera_config: The camera configuration to use.

        Returns:
            A dictionary of settings UI data.
        """
        ui_data = self.settings_registry.ui_data(
            config, camera_id=camera_id, camera_config=camera_config
        )
        extension_cards = ui_data.setdefault("extensions", [])
        runtime_by_id = {item.get("id"): item for item in self.list_extensions()}
        metadata_keys = (
            "name",
            "version",
            "author",
            "description",
            "capabilities",
            "execution",
            "frame_delivery",
            "workers",
            "active_workers",
            "pages",
            "enabled",
            "status",
            "error",
            "settings_error",
            "route_error",
            "model_error",
            "event_handler_error",
        )
        listed_ids: set[str] = set()
        for card in extension_cards:
            extension_id = card.get("id")
            listed_ids.add(extension_id)
            runtime = runtime_by_id.get(extension_id)
            if not runtime:
                card.setdefault("enabled", False)
                card.setdefault("status", "disabled")
                continue
            for key in metadata_keys:
                if key in runtime:
                    card[key] = runtime[key]
            card["enabled"] = bool(runtime.get("enabled", False))
        # Keep extensions with invalid settings declarations visible in the hub
        # even though they have no renderable fields.
        for extension_id, runtime in runtime_by_id.items():
            if extension_id in listed_ids:
                continue
            card = {
                "id": extension_id,
                "name": runtime.get("name") or str(extension_id),
                "runtime_fields": [],
                "general_fields": [],
                "tabs": [],
            }
            for key in metadata_keys:
                if key in runtime:
                    card[key] = runtime[key]
            extension_cards.append(card)
        return ui_data

    def frontend_assets(self) -> list[dict[str, Any]]:
        """
        Return declared assets for enabled extensions, preserving manifest order.

        Returns:
            A list of dictionaries of declared assets.
        """
        assets: list[dict[str, Any]] = []
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            declared = descriptor.manifest.assets
            for asset_type in ("css", "js"):
                for asset_path in declared.get(asset_type, ()):
                    assets.append({
                        "extension_id": extension_id,
                        "type": asset_type,
                        "path": asset_path,
                    })
        return assets

    def template_directories(self) -> dict[str, str | None]:
        """
        Return discovered extension template roots keyed by their isolated namespace.

        Returns:
            A dictionary of extension IDs mapped to their template roots.
        """
        return {
            extension_id: descriptor.templates_dir
            for extension_id, descriptor in sorted(self._extensions.items())
            if descriptor.templates_dir
               and os.path.isdir(descriptor.templates_dir)
        }

    def ui_components(self) -> dict[str, list[dict[str, str]]]:
        """
        Return enabled extension templates grouped by their declared core placement.

        Returns:
            A dictionary of extension IDs mapped to their template roots.
        """
        components: dict[str, list[dict[str, str]]] = {}
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            template_root = descriptor.templates_dir
            if not template_root:
                continue
            real_root = os.path.realpath(template_root)
            for component in descriptor.manifest.ui_components:
                template_path = os.path.realpath(os.path.join(real_root, component["template"]))
                if os.path.commonpath([real_root, template_path]) != real_root:
                    continue
                if not os.path.isfile(template_path):
                    continue
                components.setdefault(component["placement"], []).append({
                    "extension_id": extension_id,
                    "id": component["id"],
                    "template": f"extension_ui/{extension_id}/{component['template']}",
                })
        return components

    def ui_slot(self, slot_name: str) -> list[dict[str, str]]:
        """
        Return enabled extension components assigned to one named UI slot.

        Args:
            slot_name: Placement name such as ``counter.sidebar.top``.

        Returns:
            List of component descriptors in extension ID order.
        """
        return list(self.ui_components().get(str(slot_name), []))

    def ui_pages(self) -> list[dict[str, str]]:
        """Return standalone pages declared by enabled extensions."""
        pages: list[dict[str, str]] = []
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            manifest = descriptor.manifest
            for page in getattr(manifest, "ui_pages", ()):
                rel_path = str(page.get("path") or "/")
                if not rel_path.startswith("/"):
                    rel_path = f"/{rel_path}"
                pages.append({
                    "extension_id": extension_id,
                    "extension_name": manifest.name,
                    "id": page["id"],
                    "title": page["title"],
                    "hint": page.get("hint", ""),
                    "path": rel_path,
                    "url": f"/extensions/{extension_id}{rel_path}",
                })
        return pages

    def set_db_manager(self, db_manager: Any) -> None:
        """Attach the main application DatabaseManager for extension-owned tables."""
        self._db_manager = db_manager

    @property
    def db_manager(self) -> Any:
        """Return the attached DatabaseManager, or None when not configured."""
        return self._db_manager

    def register_extension_models(self, extension_ids: set[str] | None = None) -> dict[str, str]:
        """
        Import and create SQLAlchemy tables declared by enabled extensions.

        Discovery stays code-free: models are imported only when an extension
        is enabled. Every extension table must be namespaced with
        ``ext_<extension_id>_`` to protect core tables and other extensions.
        """
        import importlib
        from sqlalchemy import Table
        from system.db.models.base_model import Base

        if self._db_manager is None:
            return {}

        selected = (
            sorted(self._extensions)
            if extension_ids is None
            else sorted(ext_id for ext_id in extension_ids if ext_id in self._extensions)
        )
        for extension_id in selected:
            if not self.is_enabled(extension_id) or extension_id in self._registered_models:
                continue
            descriptor = self._extensions[extension_id]
            models_spec = getattr(descriptor.manifest, "models", None)
            if not models_spec:
                continue
            try:
                module_path, separator, attribute = models_spec.partition(":")
                if not separator:
                    raise ValueError(f"Invalid models target: {models_spec}")
                imported = importlib.import_module(module_path)
                target = getattr(imported, attribute)
                raw_items = target(Base) if callable(target) else target
                if raw_items is None:
                    raw_items = []
                tables: list[Table] = []
                expected_prefix = f"ext_{extension_id}_"
                for item in raw_items:
                    table = item if isinstance(item, Table) else getattr(item, "__table__", None)
                    if table is None:
                        continue
                    if not table.name.startswith(expected_prefix):
                        raise ValueError(
                            f"Extension '{extension_id}' table '{table.name}' must start with '{expected_prefix}'"
                        )
                    tables.append(table)
                if tables:
                    self._db_manager.create_extension_tables(tables)
                self._registered_models.add(extension_id)
                self.model_errors.pop(extension_id, None)
            except Exception as exc:
                self.model_errors[extension_id] = str(exc)
        return dict(self.model_errors)

    def register_extension_event_handlers(self, extension_ids: set[str] | None = None) -> dict[str, str]:
        """
        Import and register main-process event handlers for enabled extensions.

        Handlers run outside the counter loop and receive ``(event, manager)``.
        """
        import importlib

        selected = (
            sorted(self._extensions)
            if extension_ids is None
            else sorted(ext_id for ext_id in extension_ids if ext_id in self._extensions)
        )
        for extension_id in selected:
            if not self.is_enabled(extension_id):
                with self._event_handlers_lock:
                    self._event_handlers.pop(extension_id, None)
                continue
            with self._event_handlers_lock:
                if extension_id in self._event_handlers:
                    continue
            descriptor = self._extensions[extension_id]
            spec = getattr(descriptor.manifest, "event_handlers", None)
            if not spec:
                continue
            try:
                module_path, separator, attribute = spec.partition(":")
                if not separator:
                    raise ValueError(f"Invalid event_handlers target: {spec}")
                imported = importlib.import_module(module_path)
                target = getattr(imported, attribute)
                mapping = target(self) if callable(target) else target
                if not isinstance(mapping, Mapping):
                    raise TypeError(f"event_handlers target '{spec}' must return a dict of {{pattern: handler}}")
                handlers: list[tuple[str, Any]] = []
                for pattern, handler in mapping.items():
                    if not isinstance(pattern, str) or not callable(handler):
                        raise TypeError(
                            f"Extension '{extension_id}' event handler entry must be (pattern: str, callable)"
                        )
                    handlers.append((pattern, handler))
                with self._event_handlers_lock:
                    self._event_handlers[extension_id] = handlers
                self.event_handler_errors.pop(extension_id, None)
            except Exception as exc:
                self.event_handler_errors[extension_id] = str(exc)
        return dict(self.event_handler_errors)

    def _dispatch_event_handlers(self, event: dict[str, Any]) -> None:
        """Invoke registered main-process event handlers without ever failing core work."""
        event_name = event.get("name")
        if not isinstance(event_name, str) or not event_name:
            return
        with self._event_handlers_lock:
            snapshot = [
                (ext_id, list(handlers))
                for ext_id, handlers in self._event_handlers.items()
            ]
        for extension_id, handlers in snapshot:
            if not self.is_enabled(extension_id):
                continue
            for pattern, handler in handlers:
                if pattern == event_name or fnmatch.fnmatchcase(event_name, pattern):
                    try:
                        handler(event, self)
                    except Exception as exc:
                        try:
                            from system.utils.logger import Logger
                            Logger().warning(
                                f"Extension '{extension_id}' event handler failed for '{event_name}': {exc}"
                            )
                        except Exception:
                            pass

    def register_blueprints(self, app: Any) -> dict[str, str]:
        """
        Import and mount manifest-declared Flask blueprints under /extensions/<id>.

        Args:
            app: The Flask application to use.

        Returns:
            A dictionary of extension IDs mapped to their template roots.
        """
        import importlib
        import inspect

        from flask import Blueprint, abort, current_app, request

        self.route_errors = {}
        for extension_id, descriptor in sorted(self._extensions.items()):
            routes_spec = descriptor.manifest.routes
            if not routes_spec:
                continue
            try:
                module_path, separator, attribute = routes_spec.partition(":")
                if not separator:
                    raise ValueError(f"Invalid routes target: {routes_spec}")
                imported = importlib.import_module(module_path)
                target = getattr(imported, attribute)
                if isinstance(target, Blueprint):
                    blueprint = target
                elif callable(target):
                    params = [
                        p for p in inspect.signature(target).parameters.values()
                        if p.kind in (
                            inspect.Parameter.POSITIONAL_ONLY,
                            inspect.Parameter.POSITIONAL_OR_KEYWORD,
                            inspect.Parameter.VAR_POSITIONAL,
                        )
                    ]
                    blueprint = target(self) if params else target()
                else:
                    raise TypeError(f"Routes target '{routes_spec}' must be a Blueprint or factory")
                if not isinstance(blueprint, Blueprint):
                    raise TypeError(f"Routes target '{routes_spec}' did not return a Flask Blueprint")

                if not getattr(blueprint, "_cv_extension_guard_attached", False):
                    @blueprint.before_request
                    def _require_enabled_extension(_mid: str = extension_id) -> None:
                        view = current_app.view_functions.get(request.endpoint)
                        if view is not None and getattr(view, "_cv_allow_when_extension_disabled", False):
                            return
                        if not self.is_enabled(_mid):
                            abort(404)

                    blueprint._cv_extension_guard_attached = True

                app.register_blueprint(
                    blueprint,
                    url_prefix=f"/extensions/{extension_id}",
                    name=f"extension_{extension_id}",
                )
                asset_prefix = f"/extensions/{extension_id}/assets/"
                for rule in app.url_map.iter_rules():
                    if rule.endpoint.startswith(f"extension_{extension_id}.") and rule.rule.startswith(asset_prefix):
                        from system.utils.logger import Logger
                        Logger().warning(
                            f"Extension '{extension_id}' blueprint route '{rule.rule}' overlaps "
                            f"core asset prefix '{asset_prefix}'"
                        )
            except Exception as exc:
                self.route_errors[extension_id] = str(exc)
        return dict(self.route_errors)

    @staticmethod
    def _normalize_counter_event(extension_id: str, descriptor: ExtensionDescriptor, event: str) -> str:
        """
        Resolve the fully qualified EventBus name for a counter field event.

        Extension events are namespaced as ``extension.<id>.<type>``.

        Args:
            extension_id: Extension identifier.
            descriptor: Extension descriptor.
            event: Declared event name or already qualified name.

        Returns:
            Fully qualified event name.
        """
        if event.startswith("extension."):
            return event
        return f"extension.{extension_id}.{event}"

    def _counter_field_declarations(self, camera_id: str) -> list[dict[str, Any]]:
        """
        Return all normalized counter field declarations active for a camera.

        Args:
            camera_id: Camera identifier.

        Returns:
            List of declaration dictionaries.
        """
        camera_key = str(camera_id)
        result: list[dict[str, Any]] = []
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            _, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
            if not camera_settings.get(camera_key, {}).get("enabled", False):
                continue
            for field in self.settings_registry.counter_fields(extension_id):
                result.append({
                    "extension_id": extension_id,
                    "key": field["key"],
                    "name": field["key"],
                    "label": field["label"],
                    "type": "text",
                    "event": self._normalize_counter_event(extension_id, descriptor, field["event"]),
                    "source": field["source"],
                    "persist": field["persist"],
                    "ttl": field["ttl"],
                    "camera_id": camera_key,
                    "template": self._counter_field_template(descriptor, field.get("template")),
                })
        return result

    def counter_data_fields(self, camera_id: str) -> list[dict[str, Any]]:
        """
        Return operator-editable counter form fields declared by enabled extensions.

        Fields with ``persist: "event"`` are excluded: they are populated
        server-side from extension events when the counter record is saved.

        Args:
            camera_id: The camera ID to use.

        Returns:
            A list of dictionaries of counter form fields.
        """
        result: list[dict[str, Any]] = []
        for declaration in self._counter_field_declarations(camera_id):
            if declaration["persist"] == "event":
                continue
            result.append({
                key: value for key, value in declaration.items()
                if key not in {"persist", "ttl"}
            })
        return result

    def server_counter_fields(self, camera_id: str) -> list[dict[str, Any]]:
        """
        Return counter form fields populated server-side from extension events.

        Args:
            camera_id: The camera ID.

        Returns:
            List of declarations with ``persist == "event"``.
        """
        return [
            declaration for declaration in self._counter_field_declarations(camera_id)
            if declaration["persist"] == "event"
        ]

    @staticmethod
    def _shard_cameras_by_weight(
            cameras: list[str],
            camera_weights: Mapping[str, float],
            worker_count: int,
    ) -> list[list[str]]:
        """
        Partition cameras across workers using greedy LPT (heaviest-first) balancing.

        Keeps the sum of per-camera ``process_fps`` weights as even as possible
        across workers while preserving deterministic assignment.
        """
        count = max(1, min(int(worker_count), len(cameras)))
        if count == 1:
            return [sorted(str(c) for c in cameras)]

        ordered = sorted(
            (str(c) for c in cameras),
            key=lambda cam_id: (-max(0.0, float(camera_weights.get(cam_id, 1.0))), cam_id),
        )
        shards: list[list[str]] = [[] for _ in range(count)]
        loads: list[float] = [0.0 for _ in range(count)]

        for cam_id in ordered:
            weight = max(0.0, float(camera_weights.get(cam_id, 1.0)))
            target_idx = min(
                range(count),
                key=lambda idx: (loads[idx], len(shards[idx]), idx),
            )
            shards[target_idx].append(cam_id)
            loads[target_idx] += weight

        return [sorted(shard) for shard in shards if shard]

    @staticmethod
    def _resolve_worker_count(
            descriptor: ExtensionDescriptor,
            frame_options: Mapping[str, Any],
            cameras: list[str] | tuple[str, ...] | None,
    ) -> int:
        """
        Resolve effective worker count from config overrides and manifest defaults.

        Precedence:
        1. ``frames.workers_mode`` (``single``, ``per_camera``, ``fixed``)
        2. Legacy numeric ``frames.workers > 1`` (treated as ``fixed``)
        3. ``manifest.workers`` (``single``, ``per_camera``, or integer ``1..16``)
        """
        camera_count = len(cameras) if cameras else 1
        mode = frame_options.get("workers_mode")
        raw_workers = frame_options.get("workers")
        manifest_default = getattr(descriptor.manifest, "workers", "single")

        if mode == "per_camera":
            return max(1, min(16, camera_count))
        if mode == "single":
            return 1
        if mode == "fixed":
            try:
                return max(1, min(16, int(raw_workers if raw_workers is not None else 1)))
            except (TypeError, ValueError):
                return 1

        if raw_workers is not None:
            try:
                parsed = int(raw_workers)
                if parsed > 1:
                    return max(1, min(16, parsed))
            except (TypeError, ValueError):
                pass

        if manifest_default == "per_camera":
            return max(1, min(16, camera_count))
        if isinstance(manifest_default, int) and not isinstance(manifest_default, bool):
            return max(1, min(16, manifest_default))
        return 1

    @staticmethod
    def _camera_reference_keys(descriptor: ExtensionDescriptor) -> list[str]:
        """
        Return camera-scoped settings keys that reference another camera.

        Args:
            descriptor: The extension descriptor.

        Returns:
            A list of field keys with the camera reference type.
        """
        schema = descriptor.manifest.settings
        fields = schema.get("fields", []) if isinstance(schema, Mapping) else []
        if not isinstance(fields, list):
            return []
        keys: list[str] = []
        for field in fields:
            if not isinstance(field, Mapping):
                continue
            if field.get("type") != "camera" or field.get("scope") != "camera":
                continue
            key = field.get("key")
            if isinstance(key, str) and key:
                keys.append(key)
        return keys

    @staticmethod
    def _frame_camera_count(
            camera_settings: Mapping[str, Any],
            cameras: list[str] | tuple[str, ...] | None,
    ) -> int:
        """
        Count the cameras that feed one frame subscription.

        Args:
            camera_settings: Resolved per-camera settings for the extension.
            cameras: Explicit frame camera restriction, or None for all cameras.

        Returns:
            The number of cameras, never less than one.
        """
        if cameras is not None:
            return max(1, len(cameras))
        enabled = sum(
            1 for values in camera_settings.values()
            if isinstance(values, Mapping) and values.get("enabled", False)
        )
        if enabled:
            return enabled
        return max(1, len(camera_settings))

    @classmethod
    def _resolve_camera_max_fps(
            cls,
            settings: Mapping[str, Any],
            camera_settings: Mapping[str, Any],
            cameras: list[str] | tuple[str, ...] | None,
            frame_options: Mapping[str, Any],
            camera_reference_keys: list[str] | tuple[str, ...] = (),
    ) -> tuple[float, dict[str, float] | None]:
        """
        Resolve both the total delivery budget and per-camera FPS limits.

        Per-camera ``process_fps`` takes precedence over the global extension
        ``process_fps`` setting. For secondary cameras referenced by another
        camera (e.g. via ``fallback_camera``), the effective rate is the
        maximum FPS required by the referencing cameras (and the secondary
        camera itself when enabled).

        Returns:
            ``(total_max_fps, camera_max_fps_map_or_none)``.
        """
        try:
            default_fps = max(0.0, float(settings.get("process_fps", 5.0)))
        except (TypeError, ValueError):
            default_fps = 5.0

        def _cam_fps(cam_id: str) -> float:
            values = camera_settings.get(cam_id)
            if isinstance(values, Mapping) and values.get("process_fps") is not None:
                try:
                    return max(0.0, float(values.get("process_fps")))
                except (TypeError, ValueError):
                    pass
            return default_fps

        explicit = frame_options.get("max_fps")
        explicit_limit: float | None = None
        if explicit is not None:
            try:
                parsed = max(0.0, float(explicit))
                explicit_limit = parsed if parsed > 0 else None
            except (TypeError, ValueError):
                explicit_limit = None

        if cameras is None:
            total = explicit_limit if explicit_limit is not None else default_fps * cls._frame_camera_count(camera_settings, None)
            return total, None

        per_camera: dict[str, float] = {}
        camera_set = {str(c) for c in cameras}
        for cam_id in camera_set:
            values = camera_settings.get(cam_id)
            if isinstance(values, Mapping) and values.get("enabled", False):
                per_camera[cam_id] = _cam_fps(cam_id)

        if camera_reference_keys:
            for owner_id, values in camera_settings.items():
                if not isinstance(values, Mapping) or not values.get("enabled", False):
                    continue
                owner_fps = _cam_fps(str(owner_id))
                for ref_key in camera_reference_keys:
                    target = str(values.get(ref_key) or "").strip()
                    if target and target in camera_set:
                        prev = per_camera.get(target, 0.0)
                        if owner_fps > prev:
                            per_camera[target] = owner_fps

        for cam_id in camera_set:
            per_camera.setdefault(cam_id, _cam_fps(cam_id))

        per_camera_sum = sum(per_camera.values())
        if explicit_limit is not None and per_camera_sum > explicit_limit > 0:
            scale = explicit_limit / per_camera_sum
            per_camera = {cam_id: fps * scale for cam_id, fps in per_camera.items()}
            total = explicit_limit
        else:
            total = explicit_limit if explicit_limit is not None else per_camera_sum
        return total, per_camera

    @classmethod
    def _resolve_frame_max_fps(
            cls,
            settings: Mapping[str, Any],
            camera_settings: Mapping[str, Any],
            cameras: list[str] | tuple[str, ...] | None,
            frame_options: Mapping[str, Any],
    ) -> float:
        """
        Resolve the total frame delivery budget for one subscription.
        """
        total, _ = cls._resolve_camera_max_fps(settings, camera_settings, cameras, frame_options)
        return total

    def linked_frame_cameras(self, camera_id: str) -> list[str]:
        """
        Return additional cameras whose frames enabled extensions need for one camera.

        Args:
            camera_id: The main camera ID.

        Returns:
            Sorted list of referenced camera IDs.
        """
        camera_key = str(camera_id)
        result: set[str] = set()
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            keys = self._camera_reference_keys(descriptor)
            if not keys:
                continue
            _, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
            current = camera_settings.get(camera_key)
            if not isinstance(current, Mapping) or not current.get("enabled", False):
                continue
            for key in keys:
                target = str(current.get(key) or "").strip()
                if target and target != camera_key and target in camera_settings:
                    result.add(target)
        return sorted(result)

    @staticmethod
    def _counter_field_template(descriptor: ExtensionDescriptor, template: Any) -> str | None:
        """
        Resolve a safe extension-owned counter field template.

        Args:
            descriptor: The extension descriptor.
            template: The template path declared by the extension.

        Returns:
            The isolated template name, or None when the template is missing or unsafe.
        """
        if not isinstance(template, str) or not template.endswith(".html") or "\\" in template:
            return None
        parts = template.split("/")
        if template.startswith("/") or any(part in {"", ".", ".."} for part in parts):
            return None
        template_root = descriptor.templates_dir
        if not template_root:
            return None
        real_root = os.path.realpath(template_root)
        template_path = os.path.realpath(os.path.join(real_root, template))
        if os.path.commonpath([real_root, template_path]) != real_root:
            return None
        if not os.path.isfile(template_path):
            return None
        return f"extension_ui/{descriptor.manifest.id}/{template}"

    def validate_settings(self, config: Mapping[str, Any], *, extension_ids: set[str] | None = None) -> list[str]:
        """
        Validate the settings.

        Args:
            config: The configuration to use.
            extension_ids: The extension IDs to use.

        Returns:
            A list of strings of errors.
        """
        errors = self.settings_registry.validate_config(config, extension_ids=extension_ids)
        extensions = config.get("extensions", {}) if isinstance(config, Mapping) else {}
        if not isinstance(extensions, Mapping):
            return errors + ["'extensions' must be an object"]
        selected_ids = self._extensions.keys() if extension_ids is None else extension_ids
        for extension_id in selected_ids:
            if extension_id not in self._extensions:
                continue
            extension_config = extensions.get(extension_id, {})
            if not isinstance(extension_config, Mapping):
                errors.append(f"Extension '{extension_id}' configuration must be an object")
                continue
            if "enabled" in extension_config and not isinstance(extension_config["enabled"], bool):
                errors.append(f"Extension '{extension_id}' enabled must be a boolean")
            if "settings" in extension_config and not isinstance(extension_config["settings"], Mapping):
                errors.append(f"Extension '{extension_id}' settings must be an object")
            frames = extension_config.get("frames", {})
            if not isinstance(frames, Mapping):
                errors.append(f"Extension '{extension_id}' frames must be an object")
                continue
            queue_size = frames.get("queue_size", 2)
            if isinstance(queue_size, bool) or not isinstance(queue_size, int) or not 1 <= queue_size <= 64:
                errors.append(f"Extension '{extension_id}' frames.queue_size must be an integer from 1 to 64")
            max_fps = frames.get("max_fps", 0)
            if isinstance(max_fps, bool) or not isinstance(max_fps, (int, float)) or not 0 <= max_fps <= 120:
                errors.append(f"Extension '{extension_id}' frames.max_fps must be between 0 and 120")
            workers_mode = frames.get("workers_mode")
            if workers_mode is not None and workers_mode not in {"single", "per_camera", "fixed"}:
                errors.append(
                    f"Extension '{extension_id}' frames.workers_mode must be 'single', 'per_camera', or 'fixed'"
                )
            workers = frames.get("workers", 1)
            if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 16:
                errors.append(f"Extension '{extension_id}' frames.workers must be an integer from 1 to 16")
            cameras = frames.get("cameras")
            if cameras is not None and (
                    not isinstance(cameras, list) or not all(isinstance(item, str) for item in cameras)
            ):
                errors.append(f"Extension '{extension_id}' frames.cameras must be a list of camera IDs")
        return errors

    def get(self, extension_id: str) -> ExtensionDescriptor | None:
        """
        Get the extension descriptor.

        Args:
            extension_id: The extension ID to use.

        Returns:
            The extension descriptor.
        """
        return self._extensions.get(extension_id)

    def list_extensions(self) -> list[dict[str, Any]]:
        """
        List the extensions.

        Returns:
            A list of dictionaries of extensions.
        """
        from system.extensions.dependencies import inspect_dependencies

        self._refresh_runtime_statuses()
        result = []
        worker_errors = self._supervisor.last_errors()
        for extension_id, descriptor in sorted(self._extensions.items()):
            manifest = descriptor.manifest
            status = self._statuses.get(extension_id, ExtensionStatus.DISCOVERED).value
            if not self.is_enabled(extension_id) and status in {"stopped", "discovered", "starting"}:
                status = ExtensionStatus.DISABLED.value
            schema_error = self.settings_registry.settings_errors.get(extension_id)
            worker_error = worker_errors.get(extension_id)
            result.append({
                "id": extension_id, "name": manifest.name, "version": manifest.version,
                "source": descriptor.source,
                "description": manifest.description,
                "author": manifest.author,
                "capabilities": list(manifest.capabilities),
                "execution": manifest.execution.value,
                "frame_delivery": manifest.frame_delivery.value,
                "workers": manifest.workers,
                "active_workers": len(self._supervisor.worker_keys(extension_id)),
                "events": {key: list(value) for key, value in manifest.events.items()},
                "ui_live_events": bool(getattr(manifest, "ui_live_events", False)),
                "pages": [
                    {
                        "id": page["id"],
                        "title": page["title"],
                        "hint": page.get("hint", ""),
                        "path": page["path"],
                        "url": f"/extensions/{extension_id}{page['path']}",
                    }
                    for page in getattr(manifest, "ui_pages", ())
                ],
                "dependencies": inspect_dependencies(descriptor),
                "enabled": self.is_enabled(extension_id),
                "status": status,
                "error": worker_error or schema_error,
                "settings_error": schema_error,
                "route_error": self.route_errors.get(extension_id),
                "model_error": self.model_errors.get(extension_id),
                "event_handler_error": self.event_handler_errors.get(extension_id),
            })
        return result

    def is_running(self, extension_id: str) -> bool:
        """
        Check whether an extension currently has at least one running worker.

        Args:
            extension_id: The extension ID to check.

        Returns:
            True when any worker is alive, False otherwise.
        """
        return self._supervisor.is_running(extension_id)

    def live_event_names(self) -> set[str]:
        """
        Return EventBus names opted in for real-time Socket.IO forwarding.

        Includes ``extension.lifecycle`` plus ``contributes.events.publishes``
        for enabled extensions that declare ``contributes.ui.live_events: true``.
        """
        names: set[str] = {"extension.lifecycle"}
        for extension_id, descriptor in self._extensions.items():
            if not self.is_enabled(extension_id):
                continue
            if not getattr(descriptor.manifest, "ui_live_events", False):
                continue
            names.update(descriptor.manifest.events.get("publishes", ()))
        return names

    def is_enabled(self, extension_id: str) -> bool:
        """
        Check if the extension is enabled.

        Args:
            extension_id: The extension ID to use.

        Returns:
            True if the extension is enabled, False otherwise.
        """
        return bool(self._extension_config(extension_id).get("enabled", False))

    def is_enabled_for_camera(self, extension_id: str, camera_id: str) -> bool:
        """
        Check whether an extension is enabled both globally and for one camera.

        If the extension does not declare a camera-scoped ``enabled`` setting,
        returns the global ``is_enabled(extension_id)`` flag.
        """
        if not self.is_enabled(extension_id):
            return False
        descriptor = self._extensions.get(extension_id)
        if descriptor is None:
            return False
        schema = descriptor.manifest.settings
        fields = schema.get("fields", []) if isinstance(schema, Mapping) else []
        has_camera_enable = any(
            isinstance(field, Mapping)
            and field.get("key") == "enabled"
            and field.get("scope") in {"camera", "camera_default"}
            for field in fields
        )
        if not has_camera_enable:
            return True
        _, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
        return bool(camera_settings.get(str(camera_id), {}).get("enabled", False))

    def start_extension(self, extension_id: str, *, execution: ExecutionMode | str | None = None) -> None:
        """
        Start the extension.

        Args:
            extension_id: The extension ID to use.
            execution: The execution mode to use.
        
        Returns:
            None
        """
        descriptor = self._require_extension(extension_id)
        if extension_id in self.settings_registry.settings_errors:
            raise ValueError(
                f"Extension '{extension_id}' has an invalid settings schema: "
                f"{self.settings_registry.settings_errors[extension_id]}"
            )

        if self._supervisor.is_running(extension_id):
            raise RuntimeError(f"Extension '{extension_id}' is already running")

        if not self.is_enabled(extension_id):
            raise RuntimeError(f"Extension '{extension_id}' is disabled")

        # Ensure extension-owned DB tables and event handlers are ready before starting worker.
        self.register_extension_models({extension_id})
        self.register_extension_event_handlers({extension_id})

        # A broken or not-yet-configured optional extension must not prevent a
        # different, independently configured extension from starting.
        extension_validation_errors = self.validate_settings(self._config, extension_ids={extension_id})
        if extension_validation_errors:
            raise ValueError("; ".join(extension_validation_errors))
        settings, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
        selected_execution = resolve_execution_mode(execution, descriptor.manifest.execution)
        frame_capabilities = {"frame_consumer", "video_processor", "detection", "recognition"}
        wants_frames = bool(frame_capabilities.intersection(descriptor.manifest.capabilities))
        frame_options: Mapping[str, Any] = {}
        cameras: list[str] | None = None
        camera_reference_keys = self._camera_reference_keys(descriptor)
        worker_count = 1

        if wants_frames:
            raw_frame_options = self._extension_config(extension_id).get("frames", {})
            if isinstance(raw_frame_options, Mapping):
                frame_options = raw_frame_options
            raw_cameras = frame_options.get("cameras")
            if isinstance(raw_cameras, (list, tuple)):
                cameras = [str(camera_id) for camera_id in raw_cameras]

            worker_count = self._resolve_worker_count(descriptor, frame_options, cameras)

            # Extensions that declare a camera-scoped "enabled" setting should only
            # receive frames from cameras where that setting is enabled.
            schema = descriptor.manifest.settings
            fields = schema.get("fields", []) if isinstance(schema, Mapping) else []
            has_camera_enable = any(
                isinstance(field, Mapping)
                and field.get("key") == "enabled"
                and field.get("scope") in {"camera", "camera_default"}
                for field in fields
            )
            if has_camera_enable:
                enabled_cameras = {
                    str(camera_id)
                    for camera_id, values in camera_settings.items()
                    if values.get("enabled", False)
                }
                referenced_cameras: set[str] = set()
                for enabled_camera_id in enabled_cameras:
                    values = camera_settings.get(enabled_camera_id, {})
                    if not isinstance(values, Mapping):
                        continue
                    for key in camera_reference_keys:
                        target = str(values.get(key) or "").strip()
                        if target and target != enabled_camera_id and target in camera_settings:
                            referenced_cameras.add(target)
                subscribed_cameras = enabled_cameras | referenced_cameras
                cameras = (
                    [str(camera_id) for camera_id in cameras if str(camera_id) in subscribed_cameras]
                    if cameras is not None
                    else sorted(subscribed_cameras)
                )

        if wants_frames and worker_count > 1 and cameras and len(cameras) > 1:
            actual_workers = min(worker_count, len(cameras))
            _, all_camera_max_fps = self._resolve_camera_max_fps(
                settings, camera_settings, cameras, frame_options, camera_reference_keys
            )
            shards = self._shard_cameras_by_weight(cameras, all_camera_max_fps or {}, actual_workers)
            started_worker_keys: list[str] = []
            try:
                for idx, shard_cameras in enumerate(shards):
                    worker_key = f"{extension_id}#w{idx}"
                    shard_set = set(shard_cameras)
                    # Include secondary/fallback camera configs if referenced by a camera in this shard
                    shard_camera_settings: dict[str, dict[str, Any]] = {}
                    for cam_id, cam_cfg in camera_settings.items():
                        if cam_id in shard_set:
                            shard_camera_settings[cam_id] = dict(cam_cfg)
                        elif isinstance(cam_cfg, Mapping):
                            for ref_key in camera_reference_keys:
                                target = str(cam_cfg.get(ref_key) or "").strip()
                                if target in shard_set:
                                    # Keep owner camera settings so fallback attribution and target
                                    # validation work in this shard; FrameBroker only delivers shard_cameras
                                    # here, and any reference pointing outside this shard is cleared.
                                    owner_copy = dict(cam_cfg)
                                    for other_ref_key in camera_reference_keys:
                                        other_target = str(owner_copy.get(other_ref_key) or "").strip()
                                        if other_target and other_target not in shard_set:
                                            owner_copy[other_ref_key] = None
                                    shard_camera_settings[cam_id] = owner_copy
                                    break
                    total_fps, camera_max_fps = self._resolve_camera_max_fps(
                        settings, shard_camera_settings, shard_cameras, frame_options, camera_reference_keys
                    )
                    frame_queue = self.frame_broker.subscribe(
                        worker_key,
                        execution=selected_execution,
                        policy=descriptor.manifest.frame_delivery,
                        max_queue_size=frame_options.get("queue_size", 2),
                        max_fps=total_fps,
                        camera_max_fps=camera_max_fps,
                        camera_ids=shard_cameras,
                    )
                    started_worker_keys.append(worker_key)
                    context = ExtensionContext(
                        extension_id=extension_id,
                        config=settings,
                        camera_settings=shard_camera_settings,
                        data_dir=self._ensure_extension_data_dir(extension_id),
                        app_version=self._resolve_app_version(),
                    )
                    self._supervisor.start(
                        descriptor,
                        context,
                        execution=selected_execution,
                        frame_queue=frame_queue,
                        worker_id=worker_key,
                    )
            except Exception:
                self._supervisor.stop(extension_id, timeout=2.0)
                for wk in started_worker_keys:
                    self.frame_broker.unsubscribe(wk)
                raise
        else:
            frame_queue = None
            if wants_frames:
                total_fps, camera_max_fps = self._resolve_camera_max_fps(
                    settings, camera_settings, cameras, frame_options, camera_reference_keys
                )
                frame_queue = self.frame_broker.subscribe(
                    extension_id,
                    execution=selected_execution,
                    policy=descriptor.manifest.frame_delivery,
                    max_queue_size=frame_options.get("queue_size", 2),
                    max_fps=total_fps,
                    camera_max_fps=camera_max_fps,
                    camera_ids=cameras,
                )
            context = ExtensionContext(
                extension_id=extension_id,
                config=settings,
                camera_settings=camera_settings,
                data_dir=self._ensure_extension_data_dir(extension_id),
                app_version=self._resolve_app_version(),
            )
            try:
                self._supervisor.start(descriptor, context, execution=selected_execution, frame_queue=frame_queue)
            except Exception:
                self.frame_broker.unsubscribe(extension_id)
                raise

        self._statuses[extension_id] = ExtensionStatus.STARTING
        self._start_host_thread()
        self.publish_event("extension.lifecycle", {"status": "starting"}, source_extension=extension_id)

    def stop_extension(self, extension_id: str, timeout: float = 5.0) -> bool:
        """
        Stop the extension.

        Args:
            extension_id: The extension ID to use.
            timeout: The timeout to use.

        Returns:
            True if the extension stopped, False otherwise.
        """
        if extension_id not in self._extensions:
            raise KeyError(f"Unknown extension '{extension_id}'")

        worker_keys = self._supervisor.worker_keys(extension_id)
        stopped = self._supervisor.stop(extension_id, timeout=timeout)
        if stopped:
            self.frame_broker.unsubscribe(extension_id)
            for wk in worker_keys:
                self.frame_broker.unsubscribe(wk)
            self.set_host_subscription(extension_id, [])
            self._clear_counter_field_values(extension_id)

        self._statuses[extension_id] = ExtensionStatus.STOPPED if stopped else ExtensionStatus.FAILED
        self.publish_event(
            "extension.lifecycle",
            {"status": self._statuses[extension_id].value},
            source_extension=extension_id,
        )
        return stopped

    def restart_extension(
            self,
            extension_id: str,
            *,
            timeout: float = 5.0,
            execution: ExecutionMode | str | None = None
    ) -> None:
        """
        Restart the extension.

        Args:
            extension_id: The extension ID to use.
            timeout: The timeout to use.
            execution: The execution mode to use.
        
        Returns:
            None
        """
        if not self.stop_extension(extension_id, timeout=timeout):
            raise RuntimeError(f"Extension '{extension_id}' did not stop cleanly")
        self.start_extension(extension_id, execution=execution)

    def start_enabled_extensions(self) -> dict[str, str]:
        """
        Start all enabled extensions that are not yet running, isolating per-extension errors.

        Returns:
            A dictionary of extension IDs mapped to their errors.
        """
        errors: dict[str, str] = {}
        for extension_id in sorted(self._extensions):
            if not self.is_enabled(extension_id) or self._supervisor.is_running(extension_id):
                continue
            try:
                self.start_extension(extension_id)
            except Exception as exc:
                errors[extension_id] = str(exc)
        return errors

    def sync_enabled_extensions(self) -> dict[str, str]:
        """
        Stop newly disabled extensions and start enabled ones.

        Returns:
            A dictionary of extension IDs mapped to their errors.
        """
        errors: dict[str, str] = {}
        for extension_id in sorted(self._extensions):
            if not self.is_enabled(extension_id) and self._supervisor.is_running(extension_id):
                try:
                    if not self.stop_extension(extension_id, timeout=5.0):
                        errors[extension_id] = "Extension did not stop cleanly"
                except Exception as exc:
                    errors[extension_id] = str(exc)
        errors.update(self.start_enabled_extensions())
        return errors

    def reconcile_enabled_state(self, previous: Mapping[str, Any] | None) -> dict[str, str]:
        """
        Start extensions that were just enabled, stop ones that were just disabled,
        and restart a running worker when its own settings changed.

        An extension that is enabled but already stopped is left stopped. Explicit
        start remains a separate action.

        Args:
            previous: Configuration snapshot from before the save.

        Returns:
            Extension IDs mapped to error messages.
        """
        errors: dict[str, str] = {}
        previous_config = previous if isinstance(previous, Mapping) else {}
        for extension_id in sorted(self._extensions):
            was_enabled = self._enabled_in(previous_config, extension_id)
            now_enabled = self.is_enabled(extension_id)
            running = self._supervisor.is_running(extension_id)
            try:
                if not now_enabled:
                    if running and not self.stop_extension(extension_id, timeout=5.0):
                        errors[extension_id] = "Extension did not stop cleanly"
                elif not was_enabled:
                    if not running:
                        self.start_extension(extension_id)
                elif running and self._extension_inputs_changed(previous_config, self._config, extension_id):
                    self.restart_extension(extension_id)
            except Exception as exc:
                errors[extension_id] = str(exc)
        return errors

    @staticmethod
    def _enabled_in(config: Mapping[str, Any], extension_id: str) -> bool:
        """
        Read the enabled flag for one extension from a configuration snapshot.

        Args:
            config: The configuration snapshot.
            extension_id: The extension ID.

        Returns:
            True when that extension is enabled in the snapshot.
        """
        extensions = config.get("extensions", {})
        if not isinstance(extensions, Mapping):
            return False
        item = extensions.get(extension_id, {})
        return bool(item.get("enabled", False)) if isinstance(item, Mapping) else False

    @staticmethod
    def _extension_inputs_changed(
            previous: Mapping[str, Any],
            current: Mapping[str, Any],
            extension_id: str,
    ) -> bool:
        """
        Return True when settings that a running worker received at start have changed.

        Args:
            previous: Configuration before the save.
            current: Configuration after the save.
            extension_id: The extension ID.

        Returns:
            True when the worker should be restarted to see the new settings.
        """

        def slice_of(config: Mapping[str, Any]) -> dict[str, Any]:
            extensions = config.get("extensions", {})
            own = {}
            if isinstance(extensions, Mapping):
                item = extensions.get(extension_id, {})
                if isinstance(item, Mapping):
                    own = {key: value for key, value in item.items() if key != "enabled"}
            defaults = {}
            detection_default = config.get("detection_default", {})
            if isinstance(detection_default, Mapping):
                default_extensions = detection_default.get("extensions", {})
                if isinstance(default_extensions, Mapping):
                    default_item = default_extensions.get(extension_id, {})
                    if isinstance(default_item, Mapping):
                        defaults = dict(default_item)
            cameras: dict[str, Any] = {}
            detections = config.get("detections", {})
            if isinstance(detections, Mapping):
                for camera_id, camera in detections.items():
                    if not isinstance(camera, Mapping):
                        continue
                    camera_extensions = camera.get("extensions", {})
                    if isinstance(camera_extensions, Mapping) and extension_id in camera_extensions:
                        cameras[str(camera_id)] = camera_extensions.get(extension_id)
            return {"own": own, "defaults": defaults, "cameras": cameras}

        return slice_of(previous) != slice_of(current)

    def publish_frame(self, camera_id: str, frame: Any, *, timestamp: float | None = None) -> int:
        """
        Publish a source frame from an existing counter loop.

        Args:
            camera_id: The camera ID to use.
            frame: The frame to publish.
            timestamp: The timestamp to use.

        Returns:
            The number of frames published.
        """
        try:
            return self.frame_broker.publish(camera_id, frame, timestamp=timestamp, frame_type="source")
        except Exception:
            # Optional extensions must never propagate failures into counting.
            return 0

    def frame_stats(self) -> dict[str, dict[str, Any]]:
        """
        Get the frame stats, aggregating multi-worker shards under their extension ID.

        Returns:
            A dictionary of frame stats.
        """
        raw = self.frame_broker.stats()
        aggregated: dict[str, dict[str, Any]] = {}
        for sub_id, item in raw.items():
            ext_id = sub_id.split("#w", 1)[0] if "#w" in sub_id else sub_id
            if ext_id not in aggregated:
                aggregated[ext_id] = {
                    "policy": item.get("policy"),
                    "max_fps": float(item.get("max_fps") or 0.0),
                    "max_fps_by_camera": dict(item["max_fps_by_camera"]) if item.get("max_fps_by_camera") is not None else None,
                    "transport": item.get("transport", "queue"),
                    "delivered": int(item.get("delivered") or 0),
                    "dropped": int(item.get("dropped") or 0),
                    "delivered_by_camera": dict(item.get("delivered_by_camera") or {}),
                    "dropped_by_camera": dict(item.get("dropped_by_camera") or {}),
                    "workers": 1,
                }
            else:
                target = aggregated[ext_id]
                target["workers"] = int(target.get("workers", 1)) + 1
                target["max_fps"] = float(target["max_fps"]) + float(item.get("max_fps") or 0.0)
                target["delivered"] = int(target["delivered"]) + int(item.get("delivered") or 0)
                target["dropped"] = int(target["dropped"]) + int(item.get("dropped") or 0)
                if item.get("max_fps_by_camera"):
                    if target["max_fps_by_camera"] is None:
                        target["max_fps_by_camera"] = {}
                    target["max_fps_by_camera"].update(item["max_fps_by_camera"])
                for cam_id, count in (item.get("delivered_by_camera") or {}).items():
                    target["delivered_by_camera"][cam_id] = target["delivered_by_camera"].get(cam_id, 0) + int(count)
                for cam_id, count in (item.get("dropped_by_camera") or {}).items():
                    target["dropped_by_camera"][cam_id] = target["dropped_by_camera"].get(cam_id, 0) + int(count)
                if item.get("transport") != target["transport"]:
                    target["transport"] = "mixed"
        return aggregated

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll the events.

        Returns:
            A list of dictionaries of events.
        """
        events = self._supervisor.poll_events()
        self._refresh_runtime_statuses()
        public_events: list[dict[str, Any]] = []
        for event in events:
            extension_id = event.get("extension_id")
            event_type = event.get("type", "message")
            if event_type == "log":
                self._handle_worker_log(extension_id, event)
                continue
            public_events.append(event)
            name = self._worker_event_name(extension_id, event_type)
            payload = {key: value for key, value in event.items() if key not in {"extension_id", "type"}}
            try:
                self.publish_event(name, payload, source_extension=extension_id)
            except (TypeError, ValueError):
                self.publish_event(
                    "extension.event_rejected", {"reason": "non_serializable_payload"},
                    source_extension=extension_id
                )
        return public_events

    def _worker_event_name(self, extension_id: str | None, event_type: str) -> str:
        """
        Build the EventBus name for an event emitted by a worker.

        Args:
            extension_id: Source extension ID.
            event_type: Worker event type.

        Returns:
            Namespaced event name ``extension.<extension_id>.<event_type>``.
        """
        if extension_id:
            return f"extension.{extension_id}.{event_type}"
        return f"extension.{event_type}"

    def _handle_worker_log(self, extension_id: str | None, event: Mapping[str, Any]) -> None:
        """
        Forward a worker log record to the core application logger.

        Args:
            extension_id: Source extension ID.
            event: Log message emitted by ``HostClient.log``.

        Returns:
            None
        """
        level = str(event.get("level", "info")).lower()
        message = str(event.get("message", ""))
        fields = event.get("fields")
        suffix = ""
        if isinstance(fields, Mapping) and fields:
            try:
                suffix = " " + json.dumps(dict(fields), ensure_ascii=False, default=str)[:1000]
            except (TypeError, ValueError):
                suffix = ""
        try:
            from system.utils.logger import Logger
            logger = Logger()
            writer = {
                "debug": logger.debug,
                "info": logger.info,
                "warning": logger.warning,
                "error": logger.error,
            }.get(level, logger.info)

            writer(f"[extension:{extension_id or 'unknown'}] {message}{suffix}")
        except Exception:
            pass

    def _start_host_thread(self) -> None:
        """
        Start the Extension Host dispatcher thread when needed.

        Returns:
            None
        """
        with self._host_lock:
            if self._host_thread is not None and self._host_thread.is_alive():
                return
            self._host_stop.clear()
            self._host_thread = threading.Thread(
                target=self._host_loop,
                name="extension-host",
                daemon=True,
            )
            self._host_thread.start()

    def _host_loop(self) -> None:
        """
        Dispatch worker host requests and push subscribed events to workers.

        Returns:
            None
        """
        while not self._host_stop.is_set():
            try:
                self._pump_host_requests()
                self._pump_host_events()
            except Exception:
                pass
            self._host_stop.wait(0.05)

    def _pump_host_requests(self) -> None:
        """
        Process queued host API calls from all active workers.

        Returns:
            None
        """
        for extension_id, runner in self._supervisor.active_runners():
            for message in runner.poll_host_requests(limit=16):
                request_id = message.get("id")
                if not isinstance(request_id, int) or isinstance(request_id, bool):
                    continue
                try:
                    result = self._host_services.dispatch(
                        extension_id,
                        message.get("method"),
                        message.get("params")
                    )
                    response = {"id": request_id, "ok": True, "result": result}
                    # Validate transport-safety before queueing the response.
                    json.dumps(response, ensure_ascii=False, allow_nan=False)
                except Exception as exc:
                    response = {
                        "id": request_id,
                        "ok": False,
                        "error": str(exc)[:1000]
                    }
                runner.send_host_response(response)

    def _pump_host_events(self) -> None:
        """
        Forward EventBus events matching worker subscriptions.

        Returns:
            None
        """
        with self._host_lock:
            subscriptions = list(self._host_subscriptions.items())
        if not subscriptions:
            return
        runners_by_ext: dict[str, list[Any]] = {}
        for ext_id, runner in self._supervisor.active_runners():
            runners_by_ext.setdefault(ext_id, []).append(runner)
        for extension_id, (token, patterns) in subscriptions:
            targets = runners_by_ext.get(extension_id)
            if not targets:
                continue
            try:
                events = self.event_bus.receive(token, limit=200)
            except KeyError:
                continue
            for event in events:
                name = event.get("name")
                if not isinstance(name, str):
                    continue
                if any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns):
                    for runner in targets:
                        runner.push_host_event(event)

    def set_host_subscription(self, extension_id: str, names: list[str]) -> list[str]:
        """
        Replace EventBus subscriptions pushed to one extension worker.

        Args:
            extension_id: Extension ID.
            names: Event name patterns; empty list removes the subscription.

        Returns:
            Normalized list of subscribed patterns.
        """
        with self._host_lock:
            previous = self._host_subscriptions.pop(extension_id, None)
            if previous is not None:
                try:
                    self.event_bus.unsubscribe(previous[0])
                except Exception:
                    pass
            if not names:
                return []
            unique = list(dict.fromkeys(str(name) for name in names))
            exact_names = None if any(name.endswith(".*") for name in unique) else unique
            token = self.event_bus.subscribe(max_queue_size=1024, names=exact_names)
            self._host_subscriptions[extension_id] = (token, tuple(unique))
            return unique

    def runtime_settings(self, extension_id: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """
        Return the latest resolved global and per-camera settings for an extension.

        Args:
            extension_id: Extension ID.

        Returns:
            Global settings and per-camera settings mappings.
        """
        self._require_extension(extension_id)
        return self.settings_registry.runtime_settings(extension_id, self._config)

    def current_app_version(self) -> str | None:
        """
        Return the application version exposed to extension workers.

        Returns:
            The application version.
        """
        return self._resolve_app_version()

    def publish_event(
            self,
            name: str,
            payload: dict[str, Any] | None = None,
            *,
            source_extension: str | None = None
    ) -> dict[str, Any]:
        """
        Publish an event.

        Args:
            name: The name of the event.
            payload: The payload of the event.
            source_extension: The source extension of the event.

        Returns:
            A dictionary of the event.
        """
        event = self.event_bus.publish(name, payload, source_extension=source_extension)
        self._capture_counter_field_value(event)
        self._dispatch_event_handlers(event)
        return event

    def _capture_counter_field_value(self, event: Mapping[str, Any]) -> None:
        """
        Capture a server-persisted counter field value from an extension event.

        Args:
            event: Event dictionary published on the EventBus.

        Returns:
            None
        """
        source_extension = event.get("source_extension")
        payload = event.get("payload")
        event_name = event.get("name")
        if not isinstance(source_extension, str) or not isinstance(payload, Mapping):
            return
        descriptor = self._extensions.get(source_extension)
        if descriptor is None or not self.is_enabled(source_extension):
            return
        camera_id = payload.get("camera_id")
        if not isinstance(camera_id, str) or not camera_id:
            return
        matched = [
            field for field in self.settings_registry.counter_fields(source_extension)
            if field["persist"] == "event"
               and self._normalize_counter_event(source_extension, descriptor, field["event"]) == event_name
        ]
        if not matched:
            return
        _, camera_settings = self.settings_registry.runtime_settings(source_extension, self._config)
        if not camera_settings.get(camera_id, {}).get("enabled", False):
            return
        field_values = payload.get("field_values")
        for field in matched:
            if isinstance(field_values, Mapping) and field["source"] in field_values:
                value = field_values[field["source"]]
            else:
                value = payload.get(field["source"])
            if value is None:
                continue
            if isinstance(value, bool):
                pass
            elif isinstance(value, (int, float)):
                if isinstance(value, float) and not math.isfinite(value):
                    continue
            elif isinstance(value, str):
                value = value[:1000]
            else:
                # Container values are not valid scalar counter form values.
                continue
            with self._counter_values_lock:
                self._counter_field_values[(source_extension, field["key"], camera_id)] = (
                    value,
                    time.time() + field["ttl"],
                )

    def consume_counter_field_values(self, camera_id: str) -> dict[str, Any]:
        """
        Consume unexpired server-captured field values for one camera.

        Args:
            camera_id: Camera identifier.

        Returns:
            Mapping of counter field name to captured value.
        """
        camera_key = str(camera_id)
        now = time.time()
        with self._counter_values_lock:
            keys = [key for key in self._counter_field_values if key[2] == camera_key]
            entries = {key: self._counter_field_values.pop(key) for key in keys}
        if not entries:
            return {}
        active: dict[tuple[str, str], dict[str, Any]] = {}
        for extension_id in sorted(self._extensions):
            if not self.is_enabled(extension_id):
                continue
            _, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
            if not camera_settings.get(camera_key, {}).get("enabled", False):
                continue
            for field in self.settings_registry.counter_fields(extension_id):
                if field["persist"] == "event":
                    active[(extension_id, field["key"])] = field
        result: dict[str, Any] = {}
        for (extension_id, field_key, _), (value, expires_at) in sorted(entries.items()):
            if now > expires_at or (extension_id, field_key) not in active:
                continue
            if field_key not in result or result[field_key] in (None, ""):
                result[field_key] = value
        return result

    def merge_counter_field_values(self, camera_id: str, raw_custom_fields: str) -> str:
        """
        Merge server-captured extension values into a counter record payload.

        Existing non-empty operator-provided values take precedence.

        Args:
            camera_id: Camera identifier.
            raw_custom_fields: JSON string or empty value from the save request.

        Returns:
            Updated JSON string (or the original value when nothing was captured).
        """
        values = self.consume_counter_field_values(camera_id)
        if not values:
            return raw_custom_fields
        try:
            parsed = json.loads(raw_custom_fields) if raw_custom_fields else {}
        except (TypeError, ValueError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        for key, value in values.items():
            if not parsed.get(key):
                parsed[key] = value
        return json.dumps(parsed, ensure_ascii=False)

    def _clear_counter_field_values(self, extension_id: str) -> None:
        """
        Drop all pending captured values belonging to one extension.

        Args:
            extension_id: Extension identifier.
        """
        with self._counter_values_lock:
            for key in [key for key in self._counter_field_values if key[0] == extension_id]:
                self._counter_field_values.pop(key, None)

    def get_events(self, *, after_id: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """
        Get the events.

        Args:
            after_id: The after ID to use.
            limit: The limit to use.

        Returns:
            A list of dictionaries of events.
        """
        # Ingest worker IPC events before returning the shared event history.
        self.poll_events()
        return self.event_bus.history(after_id=after_id, limit=limit)

    def shutdown(self, timeout: float = 5.0) -> dict[str, bool]:
        """
        Shutdown the ExtensionManager.

        Args:
            timeout: The timeout to use.

        Returns:
            A dictionary of extension IDs mapped to their shutdown results.
        """
        results = self._supervisor.shutdown(timeout=timeout)
        self._refresh_runtime_statuses()
        with self._host_lock:
            extension_ids = list(self._host_subscriptions)
        for extension_id in extension_ids:
            self.set_host_subscription(extension_id, [])
        self._host_stop.set()
        thread = self._host_thread
        self._host_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        if all(results.values()):
            self.frame_broker.close()
        return results

    def _ensure_extension_data_dir(self, extension_id: str) -> str:
        """
        Return the worker-owned data directory for an extension, creating it on demand.

        Args:
            extension_id: The extension ID.

        Returns:
            Absolute path to ``<data_root>/<extension_id>``.
        """
        root = self._data_root
        if not root:
            from system.utils.paths import resolve_project_path
            root = resolve_project_path(os.path.join("storage", "extensions"))
        path = os.path.join(str(root), str(extension_id))
        os.makedirs(path, exist_ok=True)
        return os.path.abspath(path)

    def extension_data_dir(self, extension_id: str) -> str:
        """
        Return the data directory available to an extension.

        Args:
            extension_id: The extension ID.

        Returns:
            Absolute path to the extension data directory.
        """
        return self._ensure_extension_data_dir(extension_id)

    def _resolve_app_version(self) -> str | None:
        """
        Resolve the application version exposed to extension workers.

        Returns:
            The version string, or None when it cannot be imported.
        """
        if self._app_version is not None:
            return self._app_version
        try:
            from system.__version__ import APP_VERSION
            return str(APP_VERSION)
        except Exception:
            return None

    def _require_extension(self, extension_id: str) -> ExtensionDescriptor:
        """
        Require the extension descriptor.

        Args:
            extension_id: The extension ID to use.

        Returns:
            The extension descriptor.
        """
        descriptor = self._extensions.get(extension_id)
        if descriptor is None:
            raise KeyError(f"Unknown extension '{extension_id}'")
        return descriptor

    def _extension_config(self, extension_id: str) -> Mapping[str, Any]:
        """
        Get the extension configuration.

        Args:
            extension_id: The extension ID to use.

        Returns:
            The extension configuration.
        """
        extensions = self._config.get("extensions", {})
        if not isinstance(extensions, Mapping):
            return {}
        value = extensions.get(extension_id, {})
        return value if isinstance(value, Mapping) else {}

    def _refresh_runtime_statuses(self) -> None:
        """
        Refresh the runtime statuses.

        Returns:
            None
        """
        self._statuses.update(self._supervisor.statuses())

    def _sync_statuses(self) -> None:
        """
        Sync the statuses.

        Returns:
            None
        """
        for extension_id in self._extensions:
            if self._supervisor.is_running(extension_id):
                self._statuses[extension_id] = ExtensionStatus.RUNNING
            else:
                self._statuses[extension_id] = (
                    ExtensionStatus.STOPPED if self.is_enabled(extension_id) else ExtensionStatus.DISABLED
                )
