# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Manifest parsing and validation for CVCounter extensions."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from system.extensions.contracts import ExecutionMode, FrameDeliveryPolicy

EXTENSION_API_VERSION = 1
_EXTENSION_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_ENTRYPOINT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
_COMPONENT_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_PLACEMENT_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,95}$")
_UI_PLACEMENTS = {"head", "body_start", "before_content", "after_content", "body_end"}


@dataclass(frozen=True)
class ExtensionManifest:
    """Validated, code-free description of an installable extension."""

    id: str
    name: str
    version: str
    api_version: int
    entrypoint: str
    capabilities: tuple[str, ...] = ()
    execution: ExecutionMode = ExecutionMode.AUTO
    frame_delivery: FrameDeliveryPolicy = FrameDeliveryPolicy.LATEST
    description: str = ""
    author: str = ""
    config_schema: Mapping[str, Any] = field(default_factory=dict)
    settings_schema: Mapping[str, Any] = field(default_factory=dict)
    assets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ui_components: tuple[Mapping[str, str], ...] = ()
    routes: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExtensionManifest:
        """
        Parse an extension manifest from a dictionary.

        Args:
            data: The manifest data to parse.

        Returns:
            The parsed extension manifest.
        """
        
        if not isinstance(data, Mapping):
            raise ValueError("Extension manifest must be a JSON object")

        extension_id = data.get("id")
        if not isinstance(extension_id, str) or not _EXTENSION_ID_RE.fullmatch(extension_id):
            raise ValueError("Manifest 'id' must match ^[a-z][a-z0-9_]{1,63}$")

        name = data.get("name")
        version = data.get("version")
        entrypoint = data.get("entrypoint")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Extension '{extension_id}': 'name' is required")
        if not isinstance(version, str) or not version.strip():
            raise ValueError(f"Extension '{extension_id}': 'version' is required")
        if not isinstance(entrypoint, str) or not _ENTRYPOINT_RE.fullmatch(entrypoint):
            raise ValueError(f"Extension '{extension_id}': entrypoint must use 'python.module:Factory' syntax")

        api_version = data.get("api_version", EXTENSION_API_VERSION)
        if isinstance(api_version, bool) or not isinstance(api_version, int):
            raise ValueError(f"Extension '{extension_id}': 'api_version' must be an integer")
        if api_version != EXTENSION_API_VERSION:
            raise ValueError(
                f"Extension '{extension_id}' requires API {api_version}; "
                f"this CVCounter build supports API {EXTENSION_API_VERSION}"
            )

        capabilities = data.get("capabilities", [])
        if not isinstance(capabilities, list) or not all(
                isinstance(item, str) and item.strip() for item in capabilities
        ):
            raise ValueError(f"Extension '{extension_id}': 'capabilities' must be a list of strings")

        try:
            execution = ExecutionMode(data.get("execution", ExecutionMode.AUTO.value))
            frame_delivery = FrameDeliveryPolicy(data.get("frame_delivery", FrameDeliveryPolicy.LATEST.value))
        except ValueError as exc:
            raise ValueError(f"Extension '{extension_id}': {exc}") from exc

        config_schema = data.get("config_schema", {})
        settings_schema = data.get("settings_schema", {})
        if not isinstance(config_schema, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'config_schema' must be an object")
        if not isinstance(settings_schema, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'settings_schema' must be an object")

        raw_assets = data.get("assets", {})
        if not isinstance(raw_assets, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'assets' must be an object")

        unknown_asset_types = set(raw_assets) - {"css", "js"}
        if unknown_asset_types:
            raise ValueError(
                f"Extension '{extension_id}': unsupported asset types: "
                + ", ".join(sorted(str(item) for item in unknown_asset_types))
            )

        assets: dict[str, tuple[str, ...]] = {}
        for asset_type, extension in (("css", ".css"), ("js", ".js")):
            declared = raw_assets.get(asset_type, [])
            if not isinstance(declared, list):
                raise ValueError(f"Extension '{extension_id}': assets.{asset_type} must be a list")

            normalized: list[str] = []
            for asset_path in declared:
                if not isinstance(asset_path, str) or not asset_path.startswith("assets/"):
                    raise ValueError(f"Extension '{extension_id}': assets.{asset_type} paths must be inside assets/")

                parts = asset_path.split("/")
                if any(part in {"", ".", ".."} for part in parts) or not asset_path.endswith(extension):
                    raise ValueError(f"Extension '{extension_id}': invalid {asset_type.upper()} asset path '{asset_path}'")

                if asset_path in normalized:
                    continue
                normalized.append(asset_path)
            assets[asset_type] = tuple(normalized)

        raw_ui = data.get("ui", {})
        if not isinstance(raw_ui, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'ui' must be an object")

        raw_components = raw_ui.get("components", [])
        if not isinstance(raw_components, list):
            raise ValueError(f"Extension '{extension_id}': ui.components must be a list")

        ui_components: list[dict[str, str]] = []
        component_ids: set[str] = set()
        for component in raw_components:
            if not isinstance(component, Mapping):
                raise ValueError(f"Extension '{extension_id}': each UI component must be an object")

            component_id = component.get("id")
            template = component.get("template")
            placement = component.get("placement")
            if not isinstance(component_id, str) or not _COMPONENT_ID_RE.fullmatch(component_id):
                raise ValueError(f"Extension '{extension_id}': UI component id is invalid")

            if component_id in component_ids:
                raise ValueError(f"Extension '{extension_id}': duplicate UI component id '{component_id}'")

            if not isinstance(template, str) or not template.endswith(".html") or "\\" in template:
                raise ValueError(
                    f"Extension '{extension_id}': UI component '{component_id}' requires a relative HTML template")

            template_parts = template.split("/")
            if template.startswith("/") or any(part in {"", ".", ".."} for part in template_parts):
                raise ValueError(f"Extension '{extension_id}': UI component '{component_id}' has an unsafe template path")

            if not isinstance(placement, str) or not _PLACEMENT_RE.fullmatch(placement):
                raise ValueError(f"Extension '{extension_id}': UI component '{component_id}' has an invalid placement")

            if placement not in _UI_PLACEMENTS:
                raise ValueError(
                    f"Extension '{extension_id}': UI component '{component_id}' uses unsupported "
                    f"placement '{placement}'. Supported placements: {', '.join(sorted(_UI_PLACEMENTS))}"
                )
            component_ids.add(component_id)
            ui_components.append({
                "id": component_id,
                "template": template,
                "placement": placement,
            })

        routes = data.get("routes")
        if routes is not None and (not isinstance(routes, str) or not _ENTRYPOINT_RE.fullmatch(routes)):
            raise ValueError(f"Extension '{extension_id}': 'routes' must use 'python.module:BlueprintOrFactory' syntax")

        return cls(
            id=extension_id,
            name=name.strip(),
            version=version.strip(),
            api_version=api_version,
            entrypoint=entrypoint,
            capabilities=tuple(dict.fromkeys(capabilities)),
            execution=execution,
            frame_delivery=frame_delivery,
            description=str(data.get("description", "") or ""),
            author=str(data.get("author", "") or ""),
            config_schema=dict(config_schema),
            settings_schema=dict(settings_schema),
            assets=assets,
            ui_components=tuple(ui_components),
            routes=routes,
        )
