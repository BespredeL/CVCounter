# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Declarative extension settings schema, UI projection, and server-side validation."""
from __future__ import annotations
import json
import re
from collections.abc import Mapping
from typing import Any
from system.extensions.registry import ExtensionDescriptor
from system.utils.recognition_zone import ZoneValidationError, parse_normalized_zone

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_TAB_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_FIELD_TYPES = {
    "text",
    "number",
    "integer",
    "checkbox",
    "select",
    "textarea",
    "range",
    "zone",
    "camera",
    "secret",
    "json",
    "list",
}
_BUILTIN_TABS = {
    "general",
    "server",
    "datasets",
    "users",
    "db",
    "telemetry",
    "form",
    "detection_default",
    "detections",
    "api",
    "recording",
    "notifications"
}


class ExtensionSettingsRegistry:
    """Collect restricted settings declarations from discovered extension manifests."""

    def __init__(self) -> None:
        """
        Initialize the extension settings registry.

        Returns:
            None
        """
        self._extensions: dict[str, dict[str, Any]] = {}
        self.settings_errors: dict[str, str] = {}

    def configure(self, descriptors: Mapping[str, ExtensionDescriptor]) -> None:
        """
        Configure the extension settings registry.

        Args:
            descriptors: The descriptors.

        Returns:
            None
        """
        self._extensions = {}
        self.settings_errors = {}
        for extension_id, descriptor in descriptors.items():
            try:
                normalized = self._normalize_extension(extension_id, descriptor.manifest.settings)
                manifest_name = getattr(descriptor.manifest, "name", None)
                normalized["name"] = manifest_name or extension_id.replace("_", " ").title()
                normalized["capabilities"] = tuple(getattr(descriptor.manifest, "capabilities", ()))
                normalized["workers"] = getattr(descriptor.manifest, "workers", "single")
                self._extensions[extension_id] = normalized
            except Exception as exc:
                self.settings_errors[extension_id] = str(exc)

    @staticmethod
    def frame_field_type(key: str) -> str | None:
        """Return the coerced type for built-in ``extensions.<id>.frames.<key>`` fields."""
        return {
            "workers_mode": "select",
            "workers": "integer",
            "queue_size": "integer",
            "max_fps": "number",
        }.get(str(key))

    def field_type(self, extension_id: str, key: str, scope: str) -> str | None:
        """
        Get the field type.

        Args:
            extension_id: The extension ID.
            key: The field key.
            scope: The field scope.

        Returns:
            The field type.
        """
        declaration = self._extensions.get(extension_id, {})
        for field in declaration.get("fields", []):
            if field.get("key") == key and field.get("scope") == scope:
                return field.get("type")
        return None

    @classmethod
    def _normalize_extension(cls, extension_id: str, schema: Mapping[str, Any]) -> dict[str, Any]:
        """
        Normalize an extension.

        Args:
            extension_id: The extension ID.
            schema: The schema.

        Returns:
            The normalized extension.
        """
        if not isinstance(schema, Mapping):
            raise ValueError(f"Extension '{extension_id}' contributes.settings must be an object")

        raw_tabs, raw_fields = schema.get("tabs", []), schema.get("fields", [])
        if not isinstance(raw_tabs, list) or not isinstance(raw_fields, list):
            raise ValueError(f"Extension '{extension_id}' contributes.settings tabs and fields must be lists")

        tabs, tab_ids = cls._normalize_tabs(extension_id, raw_tabs)
        fields = cls._normalize_fields(extension_id, raw_fields, tab_ids)
        counter_fields = cls._normalize_counter_fields(extension_id, schema.get("counter_fields", []))

        return {"tabs": tabs, "fields": fields, "counter_fields": counter_fields}

    @staticmethod
    def _normalize_counter_fields(extension_id: str, raw_fields: Any) -> list[dict[str, Any]]:
        """
        Normalize counter form field declarations.

        A field with ``persist: "event"`` is filled server-side from matching
        extension events and is not rendered as an editable operator input.

        Args:
            extension_id: The extension ID.
            raw_fields: Raw ``counter_fields`` list.

        Returns:
            Normalized counter field declarations.
        """
        if raw_fields is None:
            return []
        if not isinstance(raw_fields, list):
            raise ValueError(f"Extension '{extension_id}' contributes.settings counter_fields must be a list")
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_fields:
            if not isinstance(item, Mapping):
                raise ValueError(f"Extension '{extension_id}' counter field declaration must be an object")
            key = item.get("key")
            if not isinstance(key, str) or not key or len(key) > 48 or not key.replace("_", "").isalnum():
                raise ValueError(f"Extension '{extension_id}' has an invalid counter field key")
            if key in seen:
                raise ValueError(f"Extension '{extension_id}' has duplicate counter field '{key}'")
            seen.add(key)
            label = item.get("label", key)
            event = item.get("event")
            source = item.get("source", key)
            persist = item.get("persist", "ui")
            ttl = item.get("ttl", 300)
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"Extension '{extension_id}' counter field '{key}' requires a label")
            if not isinstance(event, str) or not event.strip() or len(event) > 128:
                raise ValueError(f"Extension '{extension_id}' counter field '{key}' requires an event name")
            if not isinstance(source, str) or not source.strip() or len(source) > 64:
                raise ValueError(f"Extension '{extension_id}' counter field '{key}' has an invalid source")
            if persist not in {"ui", "event"}:
                raise ValueError(
                    f"Extension '{extension_id}' counter field '{key}' persist must be 'ui' or 'event'"
                )
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or not 1 <= ttl <= 86400:
                raise ValueError(
                    f"Extension '{extension_id}' counter field '{key}' ttl must be between 1 and 86400 seconds"
                )
            result.append({
                "key": key,
                "label": label.strip()[:100],
                "event": event.strip(),
                "source": source.strip(),
                "persist": persist,
                "ttl": float(ttl),
                "template": item.get("template"),
            })
        return result

    def counter_fields(self, extension_id: str) -> list[dict[str, Any]]:
        """
        Return normalized counter field declarations for an extension.

        Args:
            extension_id: The extension ID.

        Returns:
            List of counter field declarations.
        """
        declaration = self._extensions.get(extension_id, {})
        return [dict(field) for field in declaration.get("counter_fields", [])]

    @staticmethod
    def _normalize_tabs(extension_id: str, raw_tabs: list[Any]) -> tuple[list[dict[str, str]], set[str]]:
        """
        Normalize the tabs.

        Args:
            extension_id: The extension ID.
            raw_tabs: The raw tabs.

        Returns:
            The normalized tabs.
        """
        tabs: list[dict[str, str]] = []
        tab_ids: set[str] = set()
        for item in raw_tabs:
            if not isinstance(item, Mapping):
                raise ValueError(f"Extension '{extension_id}' tab declaration must be an object")

            tab_id, title = item.get("id"), item.get("title")
            if not isinstance(tab_id, str) or not _TAB_RE.fullmatch(tab_id):
                raise ValueError(f"Extension '{extension_id}' tab id is invalid")
            if tab_id in _BUILTIN_TABS or tab_id in tab_ids:
                raise ValueError(f"Extension '{extension_id}' tab id '{tab_id}' is reserved or duplicated")
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f"Extension '{extension_id}' tab '{tab_id}' requires a title")

            tab_ids.add(tab_id)
            tabs.append({
                "id": tab_id,
                "title": title.strip()[:80],
                "description": str(item.get("description", "") or "")[:240],
            })

        return tabs, tab_ids

    @classmethod
    def _normalize_fields(cls, extension_id: str, raw_fields: list[Any], tab_ids: set[str]) -> list[dict[str, Any]]:
        """
        Normalize the fields.

        Args:
            extension_id: The extension ID.
            raw_fields: The raw fields.
            tab_ids: The tab IDs.

        Returns:
            The normalized fields.
        """
        fields: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for item in raw_fields:
            if not isinstance(item, Mapping):
                raise ValueError(f"Extension '{extension_id}' field declaration must be an object")
            fields.append(cls._normalize_field(extension_id, item, tab_ids, seen))
        return fields

    @staticmethod
    def _normalize_field(
            extension_id: str,
            item: Mapping[str, Any],
            tab_ids: set[str],
            seen: set[tuple[str, str]],
    ) -> dict[str, Any]:
        """
        Normalize a field.

        Args:
            extension_id: The extension ID.
            item: The field item.
            tab_ids: The tab IDs.
            seen: The seen fields.

        Returns:
            The normalized field.
        """
        key, label = item.get("key"), item.get("label")
        field_type, scope, tab = item.get("type", "text"), item.get("scope", "extension"), item.get("tab", "general")
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            raise ValueError(f"Extension '{extension_id}' field key is invalid")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"Extension '{extension_id}' field '{key}' requires a label")
        if field_type not in _FIELD_TYPES:
            raise ValueError(f"Extension '{extension_id}' field '{key}' has unsupported type")
        if scope not in {"extension", "camera", "camera_default"}:
            raise ValueError(f"Extension '{extension_id}' field '{key}' has unsupported scope")
        if not isinstance(tab, str):
            raise ValueError(f"Extension '{extension_id}' field '{key}' tab must be a string")
        if scope == "extension":
            if tab not in _BUILTIN_TABS and tab not in tab_ids:
                raise ValueError(f"Extension '{extension_id}' field '{key}' references unknown tab '{tab}'")
        elif tab != scope:
            raise ValueError(f"Extension '{extension_id}' field '{key}' must use tab '{scope}' for this scope")

        identity = (scope, key)
        if identity in seen:
            raise ValueError(f"Extension '{extension_id}' has duplicate field '{key}' in scope '{scope}'")
        seen.add(identity)

        options = item.get("options", [])
        if field_type == "select":
            if not isinstance(options, list) or not options or not all(isinstance(v, str) for v in options):
                raise ValueError(f"Extension '{extension_id}' select field '{key}' requires string options")
        else:
            options = []
        required = item.get("required", False)
        if not isinstance(required, bool):
            raise ValueError(f"Extension '{extension_id}' field '{key}' required must be a boolean")

        field: dict[str, Any] = {
            "key": key,
            "label": label.strip()[:100],
            "type": field_type,
            "scope": scope,
            "tab": tab,
            "group": str(item.get("group", "") or "")[:80],
            "help": str(item.get("help", "") or "")[:240],
            "default": item.get("default"),
            "required": required,
            "options": list(options),
        }
        for bound in ("min", "max", "step"):
            if bound in item:
                val = item[bound]
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise ValueError(f"Extension '{extension_id}' field '{key}' {bound} must be numeric")
                field[bound] = val

        editor_endpoint = item.get("editor_endpoint")
        if editor_endpoint is not None:
            if field_type != "zone" or not isinstance(editor_endpoint, str) or not editor_endpoint.strip():
                raise ValueError(f"Extension '{extension_id}' field '{key}' editor_endpoint must be an endpoint name")
            field["editor_endpoint"] = editor_endpoint.strip()[:120]

        if any(bound in field for bound in ("min", "max", "step")) and field_type not in {"number", "integer", "range"}:
            raise ValueError(f"Extension '{extension_id}' field '{key}' numeric bounds require a numeric type")
        if field.get("min", float("-inf")) > field.get("max", float("inf")):
            raise ValueError(f"Extension '{extension_id}' field '{key}' min exceeds max")
        if "step" in field and field["step"] <= 0:
            raise ValueError(f"Extension '{extension_id}' field '{key}' step must be positive")

        return field

    @staticmethod
    def _mapping(value: Any) -> Mapping[str, Any]:
        """
        Map a value.

        Args:
            value: The value to map.

        Returns:
            The mapped value.
        """
        return value if isinstance(value, Mapping) else {}

    @classmethod
    def _camera_options(cls, config: Mapping[str, Any]) -> dict[str, str]:
        """
        Return configured camera IDs mapped to their display labels.

        Args:
            config: The configuration.

        Returns:
            Ordered camera labels keyed by camera ID.
        """
        detections = cls._mapping(config.get("detections", {}))
        options: dict[str, str] = {}
        for camera_id, camera in detections.items():
            label = ""
            if isinstance(camera, Mapping):
                label = str(camera.get("label") or "").strip()
            options[str(camera_id)] = label or str(camera_id)
        return options

    @staticmethod
    def _render_field(
            extension_id: str,
            field: Mapping[str, Any],
            value: Any,
            name: str | None = None,
            camera_id: str | None = None,
            camera_options: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        """
        Render a field.

        Args:
            extension_id: The extension ID.
            field: The field.
            value: The value.
            name: The name.
            camera_id: Owning camera ID for camera-scoped fields.
            camera_options: Configured camera labels keyed by camera ID.

        Returns:
            The rendered field.
        """
        result = dict(field)
        if field.get("type") == "zone":
            try:
                value = parse_normalized_zone(value)
            except ZoneValidationError:
                value = []
        elif field.get("type") == "camera":
            available = camera_options or {}
            result["options"] = [key for key in available if key != camera_id]
            result["option_labels"] = {
                key: (f"{label} ({key})" if label and label != key else key)
                for key, label in available.items()
                if key != camera_id
            }
        elif field.get("type") == "secret":
            # Never send stored secrets back to the browser. The UI renders an
            # empty password input and only replaces the stored value when the
            # administrator submits a new one.
            result["has_value"] = bool(value)
            value = ""
        elif field.get("type") == "json":
            try:
                json.dumps(value, allow_nan=False)
            except (TypeError, ValueError):
                value = None
        elif field.get("type") == "list":
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                value = []
        result.update({
            "extension_id": extension_id,
            "name": name or f"extensions-{extension_id}-settings-{field['key']}",
            "value": value
        })
        if camera_id is not None:
            result["camera_id"] = camera_id
        return result

    def camera_zone_field(self, extension_id: str, field_key: str) -> dict[str, Any] | None:
        """
        Return a camera-scoped zone field declared by an extension.

        Args:
            extension_id: Extension identifier.
            field_key: Settings field key.

        Returns:
            The normalized field, or None when the extension has no such zone.
        """
        declaration = self._extensions.get(extension_id)
        if not declaration:
            return None
        for field in declaration["fields"]:
            if field["key"] == field_key and field["type"] == "zone" and field["scope"] == "camera":
                return field
        return None

    def ui_data(
            self,
            config: Mapping[str, Any],
            *,
            camera_id: str | None = None,
            camera_config: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """
        Get the UI data.

        Args:
            config: The config.
            camera_id: The camera ID.
            camera_config: The camera config.

        Returns:
            The UI data.
        """
        global_fields: dict[str, list[dict[str, Any]]] = {}
        camera_fields: list[dict[str, Any]] = []
        camera_default_fields: list[dict[str, Any]] = []
        tabs: list[dict[str, Any]] = []
        extension_configs = self._mapping(config.get("extensions", {}))
        camera_extensions = self._mapping(self._mapping(camera_config).get("extensions", {}))
        default_extensions = self._mapping(self._mapping(config.get("detection_default", {})).get("extensions", {}))
        camera_options = self._camera_options(config)

        for extension_id, declaration in sorted(self._extensions.items()):
            extension_config = self._mapping(extension_configs.get(extension_id, {}))
            extension_values = self._mapping(extension_config.get("settings", {}))
            camera_values = self._mapping(camera_extensions.get(extension_id, {}))
            default_values = self._mapping(default_extensions.get(extension_id, {}))

            for field in declaration["fields"]:
                if field["scope"] == "extension":
                    rendered = self._render_field(
                        extension_id,
                        field,
                        extension_values.get(field["key"], field.get("default")),
                        camera_options=camera_options
                    )
                    if field["tab"] in _BUILTIN_TABS:
                        global_fields.setdefault(field["tab"], []).append(rendered)
                elif field["scope"] == "camera":
                    name = f"detections-{camera_id}-extensions-{extension_id}-{field['key']}" if camera_id else ""
                    camera_fields.append(
                        self._render_field(
                            extension_id,
                            field,
                            camera_values.get(field["key"], field.get("default")),
                            name,
                            camera_id=camera_id,
                            camera_options=camera_options
                        )
                    )
                elif field["scope"] == "camera_default":
                    name = f"detection_default-extensions-{extension_id}-{field['key']}"
                    camera_default_fields.append(
                        self._render_field(
                            extension_id,
                            field,
                            default_values.get(field["key"], field.get("default")),
                            name,
                            camera_options=camera_options
                        )
                    )

            for tab in declaration["tabs"]:
                tab_fields = [
                    self._render_field(
                        extension_id,
                        field,
                        extension_values.get(field["key"], field.get("default")),
                        camera_options=camera_options
                    )
                    for field in declaration["fields"]
                    if field["scope"] == "extension" and field["tab"] == tab["id"]
                ]
                tabs.append({**tab, "extension_id": extension_id, "fields": tab_fields})

            enabled_field = {
                "key": "enabled",
                "label": "Enable extension",
                "type": "checkbox",
                "scope": "extension",
                "tab": declaration["tabs"][0]["id"] if declaration["tabs"] else "general",
                "group": "",
                "help": "Turns the extension on and starts its worker immediately. Turning it off stops the worker without restarting the application.",
                "default": False,
                "required": False,
                "options": [],
                "extension_id": extension_id,
                "name": f"extensions-{extension_id}-enabled",
                "value": bool(extension_config.get("enabled", False)),
            }
            runtime_fields: list[dict[str, Any]] = [enabled_field]
            frame_capabilities = {"frame_consumer", "video_processor", "detection", "recognition"}
            if frame_capabilities.intersection(declaration.get("capabilities", ())):
                frame_cfg = self._mapping(extension_config.get("frames", {}))
                manifest_workers = declaration.get("workers", "single")
                if isinstance(manifest_workers, int):
                    default_mode = "fixed"
                    default_workers = manifest_workers
                elif manifest_workers == "per_camera":
                    default_mode = "per_camera"
                    default_workers = 1
                else:
                    default_mode = "single"
                    default_workers = 1
                raw_mode = frame_cfg.get("workers_mode")
                if raw_mode not in {"single", "per_camera", "fixed"}:
                    if isinstance(frame_cfg.get("workers"), int) and frame_cfg.get("workers") > 1:
                        raw_mode = "fixed"
                    else:
                        raw_mode = default_mode
                tab_id = declaration["tabs"][0]["id"] if declaration["tabs"] else "general"
                runtime_fields.extend([
                    {
                        "key": "frames_workers_mode",
                        "label": "Worker scaling mode",
                        "type": "select",
                        "scope": "extension",
                        "tab": tab_id,
                        "group": "Performance",
                        "help": "single = one shared worker; per_camera = one worker per enabled camera; fixed = custom worker count.",
                        "default": default_mode,
                        "required": False,
                        "options": ["single", "per_camera", "fixed"],
                        "extension_id": extension_id,
                        "name": f"extensions-{extension_id}-frames-workers_mode",
                        "value": raw_mode,
                    },
                    {
                        "key": "frames_workers",
                        "label": "Worker count (fixed mode)",
                        "type": "integer",
                        "scope": "extension",
                        "tab": tab_id,
                        "group": "",
                        "help": "Number of workers when scaling mode is set to 'fixed' (capped at the number of enabled cameras).",
                        "default": default_workers,
                        "required": False,
                        "options": [],
                        "min": 1,
                        "max": 16,
                        "step": 1,
                        "extension_id": extension_id,
                        "name": f"extensions-{extension_id}-frames-workers",
                        "value": frame_cfg.get("workers", default_workers),
                    },
                    {
                        "key": "frames_queue_size",
                        "label": "Frame queue size",
                        "type": "integer",
                        "scope": "extension",
                        "tab": tab_id,
                        "group": "",
                        "help": "Maximum buffered frame descriptors per worker queue.",
                        "default": 2,
                        "required": False,
                        "options": [],
                        "min": 1,
                        "max": 64,
                        "step": 1,
                        "extension_id": extension_id,
                        "name": f"extensions-{extension_id}-frames-queue_size",
                        "value": frame_cfg.get("queue_size", 2),
                    },
                    {
                        "key": "frames_max_fps",
                        "label": "Total FPS limit (0 = auto)",
                        "type": "number",
                        "scope": "extension",
                        "tab": tab_id,
                        "group": "",
                        "help": "Global FPS ceiling across all cameras for this extension. 0 uses each camera's process_fps automatically.",
                        "default": 0,
                        "required": False,
                        "options": [],
                        "min": 0,
                        "max": 120,
                        "step": 1,
                        "extension_id": extension_id,
                        "name": f"extensions-{extension_id}-frames-max_fps",
                        "value": frame_cfg.get("max_fps", 0),
                    },
                ])
            if declaration["tabs"]:
                tabs[-len(declaration["tabs"])]["fields"][0:0] = runtime_fields
            else:
                global_fields.setdefault("general", []).extend(runtime_fields)

        camera_fields_by_id = self._build_camera_extension_cards(
            self._mapping(config.get("detections", {})),
            default_extensions,
            camera_options
        )
        return {
            "global_fields": global_fields,
            "tabs": tabs,
            "camera_fields": camera_fields,
            "camera_default_fields": camera_default_fields,
            "camera_fields_by_id": camera_fields_by_id,
        }

    def _build_camera_extension_cards(
            self,
            detections: Mapping[str, Any],
            default_extensions: Mapping[str, Any],
            camera_options: Mapping[str, str] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Group per-camera extension settings into cards with explicit enable toggles.

        Args:
            detections: The detections.
            default_extensions: The default extensions.
            camera_options: Configured camera labels keyed by camera ID.

        Returns:
            The camera fields by ID.
        """
        camera_fields_by_id: dict[str, list[dict[str, Any]]] = {}
        for current_camera_id, current_camera in detections.items():
            camera_id_str = str(current_camera_id)
            current_extensions = self._mapping(self._mapping(current_camera).get("extensions", {}))
            extension_cards: list[dict[str, Any]] = []
            for extension_id, declaration in sorted(self._extensions.items()):
                extension_values = self._mapping(current_extensions.get(extension_id, {}))
                default_values = self._mapping(default_extensions.get(extension_id, {}))
                camera_fields_for_extension = [
                    self._render_field(
                        extension_id,
                        field,
                        extension_values.get(field["key"], field.get("default")),
                        f"detections-{camera_id_str}-extensions-{extension_id}-{field['key']}",
                        camera_id=camera_id_str,
                        camera_options=camera_options,
                    )
                    for field in declaration["fields"]
                    if field["scope"] == "camera"
                ]
                camera_enabled_default = next(
                    (
                        field.get("default", False)
                        for field in declaration["fields"]
                        if field["scope"] == "camera_default" and field["key"] == "enabled"
                    ),
                    False,
                )
                enabled_field = {
                    "key": "enabled",
                    "label": "Enable extension for this camera",
                    "type": "checkbox",
                    "scope": "camera",
                    "group": "",
                    "help": "",
                    "options": [],
                    "extension_id": extension_id,
                    "name": f"detections-{camera_id_str}-extensions-{extension_id}-enabled",
                    "value": bool(
                        extension_values.get("enabled", default_values.get("enabled", camera_enabled_default))
                    ),
                }
                extension_fields = [enabled_field, *camera_fields_for_extension]
                extension_cards.append({
                    "extension_id": extension_id,
                    "title": declaration.get("name", extension_id),
                    "fields": extension_fields,
                })
            if extension_cards:
                camera_fields_by_id[camera_id_str] = extension_cards
        return camera_fields_by_id

    def runtime_settings(
            self,
            extension_id: str,
            config: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """
        Resolve extension defaults plus persisted global and per-camera settings.

        Args:
            extension_id: The extension ID.
            config: The config.

        Returns:
            The global settings and the camera settings.
        """
        declaration = self._extensions.get(extension_id, {"fields": []})
        extension_values = self._mapping(self._mapping(config.get("extensions", {})).get(extension_id, {}))
        global_settings = dict(self._mapping(extension_values.get("settings", {})))
        for field in declaration["fields"]:
            if field["scope"] == "extension" and field.get("default") is not None:
                global_settings.setdefault(field["key"], field["default"])

        detections = self._mapping(config.get("detections", {}))
        default_extensions = self._mapping(self._mapping(config.get("detection_default", {})).get("extensions", {}))
        default_values = dict(self._mapping(default_extensions.get(extension_id, {})))
        for field in declaration["fields"]:
            if field["scope"] == "camera_default" and field.get("default") is not None:
                default_values.setdefault(field["key"], field["default"])

        camera_settings: dict[str, dict[str, Any]] = {}
        for camera_id, camera in detections.items():
            values = dict(default_values)
            camera_extensions = self._mapping(self._mapping(camera).get("extensions", {}))
            values.update(self._mapping(camera_extensions.get(extension_id, {})))
            for field in declaration["fields"]:
                if field["scope"] == "camera" and field.get("default") is not None:
                    values.setdefault(field["key"], field["default"])
            camera_settings[str(camera_id)] = values
        return global_settings, camera_settings

    def validate_config(
            self,
            config: Mapping[str, Any],
            *,
            extension_ids: set[str] | None = None,
    ) -> list[str]:
        """
        Validate all declarations, or only the selected extension IDs.

        Args:
            config: The config.
            extension_ids: The extension IDs.

        Returns:
            The errors.
        """
        errors, extensions = [], self._mapping(config.get("extensions", {}))
        detections = self._mapping(config.get("detections", {}))
        defaults = self._mapping(config.get("detection_default", {}))
        selected = self._extensions.items() if extension_ids is None else (
            (extension_id, declaration)
            for extension_id, declaration in self._extensions.items()
            if extension_id in extension_ids
        )
        for extension_id, declaration in selected:
            extension_config = self._mapping(extensions.get(extension_id, {}))
            extension_values = self._mapping(extension_config.get("settings", {}))
            for field in declaration["fields"]:
                scope = field["scope"]
                if scope == "extension":
                    self._validate_value(errors, extension_id, field, extension_values)
                elif scope == "camera_default":
                    values = self._mapping(self._mapping(defaults.get("extensions", {})).get(extension_id, {}))
                    self._validate_value(errors, extension_id, field, values)
                elif scope == "camera":
                    for camera_id, camera in detections.items():
                        values = self._mapping(
                            self._mapping(self._mapping(camera).get("extensions", {})).get(extension_id, {}))
                        self._validate_value(errors, f"{extension_id} (camera {camera_id})", field, values)
        return errors

    @staticmethod
    def _validate_value(
            errors: list[str],
            extension_id: str,
            field: Mapping[str, Any],
            values: Mapping[str, Any]
    ) -> None:
        """
        Validate a value.

        Args:
            errors: The errors.
            extension_id: The extension ID.
            field: The field.
            values: The values.

        Returns:
            None
        """
        key = field["key"]
        prefix = f"Extension '{extension_id}' setting '{key}'"
        if key not in values:
            if field.get("required") and field.get("default") is None:
                errors.append(f"{prefix} is required")
                return
            if field.get("default") is None:
                return
            value = field["default"]
        else:
            value = values[key]
        kind = field["type"]
        if kind in {"text", "textarea", "secret"}:
            valid = isinstance(value, str)
        elif kind == "list":
            valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
        elif kind == "json":
            valid = isinstance(value, (dict, list))
            if valid:
                try:
                    json.dumps(value, allow_nan=False)
                except (TypeError, ValueError):
                    valid = False
        elif kind == "checkbox":
            valid = isinstance(value, bool)
        elif kind == "integer":
            valid = isinstance(value, int) and not isinstance(value, bool)
        elif kind in {"number", "range"}:
            valid = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "select":
            valid = isinstance(value, str) and value in field["options"]
        elif kind == "camera":
            valid = value is None or isinstance(value, str)
        elif kind == "zone":
            try:
                parse_normalized_zone(value)
                valid = True
            except ZoneValidationError:
                valid = False
        else:
            valid = False
        if not valid:
            errors.append(f"{prefix} has an invalid value for type '{kind}'")
            return
        if kind == "secret" and field.get("required") and not value:
            errors.append(f"{prefix} is required")
            return
        if kind in {"integer", "number", "range"}:
            if "min" in field and value < field["min"]:
                errors.append(f"{prefix} must be >= {field['min']}")
            if "max" in field and value > field["max"]:
                errors.append(f"{prefix} must be <= {field['max']}")
