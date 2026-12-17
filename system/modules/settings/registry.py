# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Declarative module settings schema, UI projection, and server-side validation."""
from __future__ import annotations
import re
from collections.abc import Mapping
from typing import Any
from system.modules.registry import ModuleDescriptor
from system.utils.recognition_zone import ZoneValidationError, parse_normalized_zone

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_TAB_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_FIELD_TYPES = {"text", "number", "integer", "checkbox", "select", "textarea", "range", "zone"}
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


class ModuleSettingsRegistry:
    """Collect restricted settings declarations from discovered module manifests."""

    def __init__(self) -> None:
        """
        Initialize the module settings registry.

        Returns:
            None
        """
        self._modules: dict[str, dict[str, Any]] = {}
        self.settings_errors: dict[str, str] = {}

    def configure(self, descriptors: Mapping[str, ModuleDescriptor]) -> None:
        """
        Configure the module settings registry.

        Args:
            descriptors: The descriptors.

        Returns:
            None
        """
        self._modules = {}
        self.settings_errors = {}
        for module_id, descriptor in descriptors.items():
            try:
                normalized = self._normalize_module(module_id, descriptor.manifest.settings_schema)
                manifest_name = getattr(descriptor.manifest, "name", None)
                normalized["name"] = manifest_name or module_id.replace("_", " ").title()
                self._modules[module_id] = normalized
            except Exception as exc:
                self.settings_errors[module_id] = str(exc)

    def field_type(self, module_id: str, key: str, scope: str) -> str | None:
        """
        Get the field type.

        Args:
            module_id: The module ID.
            key: The field key.
            scope: The field scope.

        Returns:
            The field type.
        """
        declaration = self._modules.get(module_id, {})
        for field in declaration.get("fields", []):
            if field.get("key") == key and field.get("scope") == scope:
                return field.get("type")
        return None

    @classmethod
    def _normalize_module(cls, module_id: str, schema: Mapping[str, Any]) -> dict[str, Any]:
        """
        Normalize a module.

        Args:
            module_id: The module ID.
            schema: The schema.

        Returns:
            The normalized module.
        """
        if not isinstance(schema, Mapping):
            raise ValueError(f"Module '{module_id}' settings_schema must be an object")

        raw_tabs, raw_fields = schema.get("tabs", []), schema.get("fields", [])
        if not isinstance(raw_tabs, list) or not isinstance(raw_fields, list):
            raise ValueError(f"Module '{module_id}' settings_schema tabs and fields must be lists")

        tabs, tab_ids = cls._normalize_tabs(module_id, raw_tabs)
        fields = cls._normalize_fields(module_id, raw_fields, tab_ids)

        return {"tabs": tabs, "fields": fields}

    @staticmethod
    def _normalize_tabs(module_id: str, raw_tabs: list[Any]) -> tuple[list[dict[str, str]], set[str]]:
        """
        Normalize the tabs.

        Args:
            module_id: The module ID.
            raw_tabs: The raw tabs.

        Returns:
            The normalized tabs.
        """
        tabs: list[dict[str, str]] = []
        tab_ids: set[str] = set()
        for item in raw_tabs:
            if not isinstance(item, Mapping):
                raise ValueError(f"Module '{module_id}' tab declaration must be an object")

            tab_id, title = item.get("id"), item.get("title")
            if not isinstance(tab_id, str) or not _TAB_RE.fullmatch(tab_id):
                raise ValueError(f"Module '{module_id}' tab id is invalid")
            if tab_id in _BUILTIN_TABS or tab_id in tab_ids:
                raise ValueError(f"Module '{module_id}' tab id '{tab_id}' is reserved or duplicated")
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f"Module '{module_id}' tab '{tab_id}' requires a title")

            tab_ids.add(tab_id)
            tabs.append({
                "id": tab_id,
                "title": title.strip()[:80],
                "description": str(item.get("description", "") or "")[:240],
            })

        return tabs, tab_ids

    @classmethod
    def _normalize_fields(cls, module_id: str, raw_fields: list[Any], tab_ids: set[str]) -> list[dict[str, Any]]:
        """
        Normalize the fields.

        Args:
            module_id: The module ID.
            raw_fields: The raw fields.
            tab_ids: The tab IDs.

        Returns:
            The normalized fields.
        """
        fields: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for item in raw_fields:
            if not isinstance(item, Mapping):
                raise ValueError(f"Module '{module_id}' field declaration must be an object")
            fields.append(cls._normalize_field(module_id, item, tab_ids, seen))
        return fields

    @staticmethod
    def _normalize_field(
            module_id: str,
            item: Mapping[str, Any],
            tab_ids: set[str],
            seen: set[tuple[str, str]],
    ) -> dict[str, Any]:
        """
        Normalize a field.

        Args:
            module_id: The module ID.
            item: The field item.
            tab_ids: The tab IDs.
            seen: The seen fields.

        Returns:
            The normalized field.
        """
        key, label = item.get("key"), item.get("label")
        field_type, scope, tab = item.get("type", "text"), item.get("scope", "module"), item.get("tab", "general")
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            raise ValueError(f"Module '{module_id}' field key is invalid")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"Module '{module_id}' field '{key}' requires a label")
        if field_type not in _FIELD_TYPES:
            raise ValueError(f"Module '{module_id}' field '{key}' has unsupported type")
        if scope not in {"module", "camera", "camera_default"}:
            raise ValueError(f"Module '{module_id}' field '{key}' has unsupported scope")
        if not isinstance(tab, str):
            raise ValueError(f"Module '{module_id}' field '{key}' tab must be a string")
        if scope == "module":
            if tab not in _BUILTIN_TABS and tab not in tab_ids:
                raise ValueError(f"Module '{module_id}' field '{key}' references unknown tab '{tab}'")
        elif tab != scope:
            raise ValueError(f"Module '{module_id}' field '{key}' must use tab '{scope}' for this scope")

        identity = (scope, key)
        if identity in seen:
            raise ValueError(f"Module '{module_id}' has duplicate field '{key}' in scope '{scope}'")
        seen.add(identity)

        options = item.get("options", [])
        if field_type == "select":
            if not isinstance(options, list) or not options or not all(isinstance(v, str) for v in options):
                raise ValueError(f"Module '{module_id}' select field '{key}' requires string options")
        else:
            options = []
        required = item.get("required", False)
        if not isinstance(required, bool):
            raise ValueError(f"Module '{module_id}' field '{key}' required must be a boolean")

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
                    raise ValueError(f"Module '{module_id}' field '{key}' {bound} must be numeric")
                field[bound] = val

        if any(bound in field for bound in ("min", "max", "step")) and field_type not in {"number", "integer", "range"}:
            raise ValueError(f"Module '{module_id}' field '{key}' numeric bounds require a numeric type")
        if field.get("min", float("-inf")) > field.get("max", float("inf")):
            raise ValueError(f"Module '{module_id}' field '{key}' min exceeds max")
        if "step" in field and field["step"] <= 0:
            raise ValueError(f"Module '{module_id}' field '{key}' step must be positive")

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

    @staticmethod
    def _render_field(
            module_id: str,
            field: Mapping[str, Any],
            value: Any,
            name: str | None = None,
            camera_id: str | None = None
    ) -> dict[str, Any]:
        """
        Render a field.

        Args:
            module_id: The module ID.
            field: The field.
            value: The value.
            name: The name.
            camera_id: Owning camera ID for camera-scoped fields.

        Returns:
            The rendered field.
        """
        result = dict(field)
        if field.get("type") == "zone":
            try:
                value = parse_normalized_zone(value)
            except ZoneValidationError:
                value = []
        result.update({
            "module_id": module_id,
            "name": name or f"modules-{module_id}-settings-{field['key']}",
            "value": value
        })
        if camera_id is not None:
            result["camera_id"] = camera_id
        return result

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
        module_configs = self._mapping(config.get("modules", {}))
        camera_modules = self._mapping(self._mapping(camera_config).get("modules", {}))
        default_modules = self._mapping(self._mapping(config.get("detection_default", {})).get("modules", {}))

        for module_id, declaration in sorted(self._modules.items()):
            module_config = self._mapping(module_configs.get(module_id, {}))
            module_values = self._mapping(module_config.get("settings", {}))
            camera_values = self._mapping(camera_modules.get(module_id, {}))
            default_values = self._mapping(default_modules.get(module_id, {}))

            for field in declaration["fields"]:
                if field["scope"] == "module":
                    rendered = self._render_field(
                        module_id,
                        field,
                        module_values.get(field["key"], field.get("default"))
                    )
                    if field["tab"] in _BUILTIN_TABS:
                        global_fields.setdefault(field["tab"], []).append(rendered)
                elif field["scope"] == "camera":
                    name = f"detections-{camera_id}-modules-{module_id}-{field['key']}" if camera_id else ""
                    camera_fields.append(
                        self._render_field(
                            module_id,
                            field,
                            camera_values.get(field["key"], field.get("default")),
                            name,
                            camera_id=camera_id
                        )
                    )
                elif field["scope"] == "camera_default":
                    name = f"detection_default-modules-{module_id}-{field['key']}"
                    camera_default_fields.append(
                        self._render_field(
                            module_id,
                            field,
                            default_values.get(field["key"], field.get("default")),
                            name
                        )
                    )

            for tab in declaration["tabs"]:
                tab_fields = [
                    self._render_field(module_id, field, module_values.get(field["key"], field.get("default")))
                    for field in declaration["fields"]
                    if field["scope"] == "module" and field["tab"] == tab["id"]
                ]
                tabs.append({**tab, "module_id": module_id, "fields": tab_fields})

            enabled_field = {
                "key": "enabled",
                "label": "Enable module",
                "type": "checkbox",
                "scope": "module",
                "tab": declaration["tabs"][0]["id"] if declaration["tabs"] else "general",
                "group": "",
                "help": "Enables the module and starts it automatically when the application or a counter starts.",
                "default": False,
                "required": False,
                "options": [],
                "module_id": module_id,
                "name": f"modules-{module_id}-enabled",
                "value": bool(module_config.get("enabled", False)),
            }
            if declaration["tabs"]:
                tabs[-len(declaration["tabs"])]["fields"].insert(0, enabled_field)
            else:
                global_fields.setdefault("general", []).append(enabled_field)

        camera_fields_by_id = self._build_camera_module_cards(
            self._mapping(config.get("detections", {})),
            default_modules
        )
        return {
            "global_fields": global_fields,
            "tabs": tabs,
            "camera_fields": camera_fields,
            "camera_default_fields": camera_default_fields,
            "camera_fields_by_id": camera_fields_by_id,
        }

    def _build_camera_module_cards(
            self,
            detections: Mapping[str, Any],
            default_modules: Mapping[str, Any],
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Group per-camera module settings into cards with explicit enable toggles.

        Args:
            detections: The detections.
            default_modules: The default modules.

        Returns:
            The camera fields by ID.
        """
        camera_fields_by_id: dict[str, list[dict[str, Any]]] = {}
        for current_camera_id, current_camera in detections.items():
            camera_id_str = str(current_camera_id)
            current_modules = self._mapping(self._mapping(current_camera).get("modules", {}))
            module_cards: list[dict[str, Any]] = []
            for module_id, declaration in sorted(self._modules.items()):
                module_values = self._mapping(current_modules.get(module_id, {}))
                default_values = self._mapping(default_modules.get(module_id, {}))
                camera_fields_for_module = [
                    self._render_field(
                        module_id,
                        field,
                        module_values.get(field["key"], field.get("default")),
                        f"detections-{camera_id_str}-modules-{module_id}-{field['key']}",
                        camera_id=camera_id_str,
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
                    "label": "Enable module for this camera",
                    "type": "checkbox",
                    "scope": "camera",
                    "group": "",
                    "help": "",
                    "options": [],
                    "module_id": module_id,
                    "name": f"detections-{camera_id_str}-modules-{module_id}-enabled",
                    "value": bool(
                        module_values.get("enabled", default_values.get("enabled", camera_enabled_default))
                    ),
                }
                module_fields = [enabled_field, *camera_fields_for_module]
                module_cards.append({
                    "module_id": module_id,
                    "title": declaration.get("name", module_id),
                    "fields": module_fields,
                })
            if module_cards:
                camera_fields_by_id[camera_id_str] = module_cards
        return camera_fields_by_id

    def runtime_settings(
            self,
            module_id: str,
            config: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """
        Resolve module defaults plus persisted global and per-camera settings.

        Args:
            module_id: The module ID.
            config: The config.

        Returns:
            The global settings and the camera settings.
        """
        declaration = self._modules.get(module_id, {"fields": []})
        module_values = self._mapping(self._mapping(config.get("modules", {})).get(module_id, {}))
        global_settings = dict(self._mapping(module_values.get("settings", {})))
        for field in declaration["fields"]:
            if field["scope"] == "module" and field.get("default") is not None:
                global_settings.setdefault(field["key"], field["default"])

        detections = self._mapping(config.get("detections", {}))
        default_modules = self._mapping(self._mapping(config.get("detection_default", {})).get("modules", {}))
        default_values = dict(self._mapping(default_modules.get(module_id, {})))
        for field in declaration["fields"]:
            if field["scope"] == "camera_default" and field.get("default") is not None:
                default_values.setdefault(field["key"], field["default"])

        camera_settings: dict[str, dict[str, Any]] = {}
        for camera_id, camera in detections.items():
            values = dict(default_values)
            camera_modules = self._mapping(self._mapping(camera).get("modules", {}))
            values.update(self._mapping(camera_modules.get(module_id, {})))
            for field in declaration["fields"]:
                if field["scope"] == "camera" and field.get("default") is not None:
                    values.setdefault(field["key"], field["default"])
            camera_settings[str(camera_id)] = values
        return global_settings, camera_settings

    def validate_config(
            self,
            config: Mapping[str, Any],
            *,
            module_ids: set[str] | None = None,
    ) -> list[str]:
        """
        Validate all declarations, or only the selected module IDs.

        Args:
            config: The config.
            module_ids: The module IDs.

        Returns:
            The errors.
        """
        errors, modules = [], self._mapping(config.get("modules", {}))
        detections = self._mapping(config.get("detections", {}))
        defaults = self._mapping(config.get("detection_default", {}))
        selected = self._modules.items() if module_ids is None else (
            (module_id, declaration)
            for module_id, declaration in self._modules.items()
            if module_id in module_ids
        )
        for module_id, declaration in selected:
            module_config = self._mapping(modules.get(module_id, {}))
            module_values = self._mapping(module_config.get("settings", {}))
            for field in declaration["fields"]:
                scope = field["scope"]
                if scope == "module":
                    self._validate_value(errors, module_id, field, module_values)
                elif scope == "camera_default":
                    values = self._mapping(self._mapping(defaults.get("modules", {})).get(module_id, {}))
                    self._validate_value(errors, module_id, field, values)
                elif scope == "camera":
                    for camera_id, camera in detections.items():
                        values = self._mapping(
                            self._mapping(self._mapping(camera).get("modules", {})).get(module_id, {}))
                        self._validate_value(errors, f"{module_id} (camera {camera_id})", field, values)
        return errors

    @staticmethod
    def _validate_value(
            errors: list[str],
            module_id: str,
            field: Mapping[str, Any],
            values: Mapping[str, Any]
    ) -> None:
        """
        Validate a value.

        Args:
            errors: The errors.
            module_id: The module ID.
            field: The field.
            values: The values.

        Returns:
            None
        """
        key = field["key"]
        prefix = f"Module '{module_id}' setting '{key}'"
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
        if kind in {"text", "textarea"}:
            valid = isinstance(value, str)
        elif kind == "checkbox":
            valid = isinstance(value, bool)
        elif kind == "integer":
            valid = isinstance(value, int) and not isinstance(value, bool)
        elif kind in {"number", "range"}:
            valid = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "select":
            valid = isinstance(value, str) and value in field["options"]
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
        if kind in {"integer", "number", "range"}:
            if "min" in field and value < field["min"]:
                errors.append(f"{prefix} must be >= {field['min']}")
            if "max" in field and value > field["max"]:
                errors.append(f"{prefix} must be <= {field['max']}")
