# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Application-facing extension catalog and lifecycle facade."""
from __future__ import annotations
import os
from collections.abc import Mapping
from typing import Any
from system.extensions.contracts import ExecutionMode, ExtensionContext, ExtensionStatus
from system.extensions.events.bus import EventBus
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
            frame_broker: FrameBroker | None = None
    ) -> None:
        """
        Initialize the ExtensionManager.

        Args:
            registry: The extension registry to use.
            config: The configuration to use.
            frame_broker: The frame broker to use.

        Returns:
            None
        """
        self.registry = registry
        self._config = config if isinstance(config, Mapping) else {}
        self._extensions: dict[str, ExtensionDescriptor] = {}
        self._statuses: dict[str, ExtensionStatus] = {}
        self._supervisor = ExtensionSupervisor()
        self.frame_broker = frame_broker or FrameBroker()
        self.settings_registry = ExtensionSettingsRegistry()
        self.event_bus = EventBus()
        self.route_errors: dict[str, str] = {}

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
        return self.settings_registry.ui_data(config, camera_id=camera_id, camera_config=camera_config)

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
            except Exception as exc:
                self.route_errors[extension_id] = str(exc)
        return dict(self.route_errors)

    def counter_data_fields(self, camera_id: str) -> list[dict[str, Any]]:
        """
        Return safe counter form fields declared by enabled extensions for one camera.

        Args:
            camera_id: The camera ID to use.

        Returns:
            A list of dictionaries of counter form fields.
        """
        result: list[dict[str, Any]] = []
        for extension_id, descriptor in sorted(self._extensions.items()):
            if not self.is_enabled(extension_id):
                continue
            _, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
            if not camera_settings.get(str(camera_id), {}).get("enabled", False):
                continue
            schema = descriptor.manifest.settings_schema
            declarations = schema.get("counter_fields", []) if isinstance(schema, Mapping) else []
            if not isinstance(declarations, list):
                continue
            for field in declarations:
                if not isinstance(field, Mapping):
                    continue
                key = field.get("key")
                event = field.get("event")
                source = field.get("source", key)
                label = field.get("label", key)
                if not all(isinstance(value, str) and value for value in (key, event, source, label)):
                    continue
                if not key.replace("_", "").isalnum() or len(key) > 48:
                    continue
                result.append({
                    "extension_id": extension_id, "key": key, "name": key,
                    "label": label, "type": "text",
                    "event": event if event.startswith("extension.") else f"extension.{event}",
                    "source": source, "camera_id": str(camera_id),
                    "template": self._counter_field_template(descriptor, field.get("template")),
                })
        return result

    @staticmethod
    def _camera_reference_keys(descriptor: ExtensionDescriptor) -> list[str]:
        """
        Return camera-scoped settings keys that reference another camera.

        Args:
            descriptor: The extension descriptor.

        Returns:
            A list of field keys with the camera reference type.
        """
        schema = descriptor.manifest.settings_schema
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
                "api_version": manifest.api_version, "source": descriptor.source,
                "description": manifest.description,
                "author": manifest.author,
                "capabilities": list(manifest.capabilities),
                "execution": manifest.execution.value,
                "frame_delivery": manifest.frame_delivery.value,
                "enabled": self.is_enabled(extension_id),
                "status": status,
                "error": worker_error or schema_error,
                "settings_error": schema_error,
                "route_error": self.route_errors.get(extension_id),
            })
        return result

    def is_enabled(self, extension_id: str) -> bool:
        """
        Check if the extension is enabled.

        Args:
            extension_id: The extension ID to use.

        Returns:
            True if the extension is enabled, False otherwise.
        """
        return bool(self._extension_config(extension_id).get("enabled", False))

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

        # A broken or not-yet-configured optional extension must not prevent a
        # different, independently configured extension from starting.
        extension_validation_errors = self.validate_settings(self._config, extension_ids={extension_id})
        if extension_validation_errors:
            raise ValueError("; ".join(extension_validation_errors))
        settings, camera_settings = self.settings_registry.runtime_settings(extension_id, self._config)
        selected_execution = resolve_execution_mode(execution, descriptor.manifest.execution)
        frame_queue = None
        frame_capabilities = {"frame_consumer", "video_processor", "detection", "recognition"}
        if frame_capabilities.intersection(descriptor.manifest.capabilities):
            frame_options = self._extension_config(extension_id).get("frames", {})
            if not isinstance(frame_options, Mapping):
                frame_options = {}
            cameras = frame_options.get("cameras")
            if not isinstance(cameras, (list, tuple)):
                cameras = None

            # Extensions that declare a camera-scoped "enabled" setting should only
            # receive frames from cameras where that setting is enabled. Keep the
            # generic subscription behavior unchanged for extensions without such a
            # declaration; an empty resolved list deliberately means no cameras.
            schema = descriptor.manifest.settings_schema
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
                camera_reference_keys = self._camera_reference_keys(descriptor)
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

            frame_queue = self.frame_broker.subscribe(
                extension_id,
                execution=selected_execution,
                policy=descriptor.manifest.frame_delivery,
                max_queue_size=frame_options.get("queue_size", 2),
                max_fps=frame_options.get("max_fps", settings.get("process_fps", 5.0)),
                camera_ids=cameras,
            )
        context = ExtensionContext(extension_id=extension_id, config=settings, camera_settings=camera_settings)
        try:
            self._supervisor.start(descriptor, context, execution=selected_execution, frame_queue=frame_queue)
        except Exception:
            self.frame_broker.unsubscribe(extension_id)
            raise
        self._statuses[extension_id] = ExtensionStatus.STARTING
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

        stopped = self._supervisor.stop(extension_id, timeout=timeout)
        if stopped:
            self.frame_broker.unsubscribe(extension_id)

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

    def frame_stats(self) -> dict[str, dict[str, int | float | str]]:
        """
        Get the frame stats.

        Returns:
            A dictionary of frame stats.
        """
        return self.frame_broker.stats()

    def poll_events(self) -> list[dict[str, Any]]:
        """
        Poll the events.

        Returns:
            A list of dictionaries of events.
        """
        events = self._supervisor.poll_events()
        self._refresh_runtime_statuses()
        for event in events:
            extension_id = event.get("extension_id")
            event_type = event.get("type", "message")
            name = f"extension.{event_type}"
            payload = {key: value for key, value in event.items() if key not in {"extension_id", "type"}}
            try:
                self.publish_event(name, payload, source_extension=extension_id)
            except (TypeError, ValueError):
                self.publish_event(
                    "extension.event_rejected", {"reason": "non_serializable_payload"},
                    source_extension=extension_id
                )
        return events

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
        return self.event_bus.publish(name, payload, source_extension=source_extension)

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
        if all(results.values()):
            self.frame_broker.close()
        return results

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
