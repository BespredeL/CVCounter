# -*- coding: utf-8 -*-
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

_EXTENSION_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_ENTRYPOINT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
_COMPONENT_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_PLACEMENT_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,95}$")
_EVENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*(\.\*)?$")
GLOBAL_UI_PLACEMENTS = frozenset({
    "head",
    "body_start",
    "before_content",
    "after_content",
    "body_end"
})
NAMED_UI_SLOTS = frozenset({
    "page.header.actions",
    "dashboard.before_cards",
    "dashboard.after_cards",
    "counter.sidebar.top",
    "counter.sidebar.after_fields",
    "counter.sidebar.bottom",
    "counter.settings.top",
    "counter.settings.bottom",
    "settings.before_tabs",
    "settings.after_tabs",
})
SUPPORTED_UI_PLACEMENTS = GLOBAL_UI_PLACEMENTS | NAMED_UI_SLOTS
_TOP_LEVEL_KEYS = {
    "id",
    "name",
    "version",
    "entrypoint",
    "execution",
    "frame_delivery",
    "workers",
    "description",
    "author",
    "dependencies",
    "contributes",
}
_CONTRIBUTION_KEYS = {
    "settings",
    "counter_fields",
    "routes",
    "models",
    "event_handlers",
    "ui",
    "assets",
    "events",
    "capabilities",
}


@dataclass(frozen=True)
class ExtensionManifest:
    """Validated, code-free description of an installable extension."""

    id: str
    name: str
    version: str
    entrypoint: str
    capabilities: tuple[str, ...] = ()
    execution: ExecutionMode = ExecutionMode.AUTO
    frame_delivery: FrameDeliveryPolicy = FrameDeliveryPolicy.LATEST
    workers: str | int = "single"
    description: str = ""
    author: str = ""
    settings: Mapping[str, Any] = field(default_factory=dict)
    assets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ui_components: tuple[Mapping[str, str], ...] = ()
    ui_pages: tuple[Mapping[str, str], ...] = ()
    ui_live_events: bool = False
    routes: str | None = None
    models: str | None = None
    event_handlers: str | None = None
    dependencies: Mapping[str, Any] = field(default_factory=dict)
    events: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExtensionManifest:
        """
        Parse an extension manifest from a dictionary.
        All integration points are declared inside the ``contributes`` object.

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

        unknown = sorted(set(data) - _TOP_LEVEL_KEYS)
        if unknown:
            raise ValueError(f"Extension '{extension_id}': unsupported top-level keys: {', '.join(unknown)}")

        contributes = data.get("contributes")
        if not isinstance(contributes, Mapping):
            raise ValueError(f"Extension '{extension_id}': requires a 'contributes' object")
        unknown_contributions = sorted(set(contributes) - _CONTRIBUTION_KEYS)
        if unknown_contributions:
            raise ValueError(
                f"Extension '{extension_id}': unsupported contributes keys: {', '.join(unknown_contributions)}"
            )

        try:
            execution = ExecutionMode(data.get("execution", ExecutionMode.AUTO.value))
            frame_delivery = FrameDeliveryPolicy(data.get("frame_delivery", FrameDeliveryPolicy.LATEST.value))
        except ValueError as exc:
            raise ValueError(f"Extension '{extension_id}': {exc}") from exc

        workers = cls._normalize_workers(extension_id, data.get("workers", "single"))

        raw_settings = contributes.get("settings", {})
        if not isinstance(raw_settings, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'contributes.settings' must be an object")
        settings = dict(raw_settings)
        counter_fields = contributes.get("counter_fields")
        if counter_fields is not None:
            if not isinstance(counter_fields, list):
                raise ValueError(f"Extension '{extension_id}': 'contributes.counter_fields' must be a list")
            if "counter_fields" in settings:
                raise ValueError(
                    f"Extension '{extension_id}': declare counter fields in contributes.counter_fields "
                    f"or contributes.settings.counter_fields, not both"
                )
            settings["counter_fields"] = list(counter_fields)

        raw_ui = contributes.get("ui", {})
        ui_components = cls._normalize_ui(extension_id, raw_ui)
        ui_pages = cls._normalize_ui_pages(extension_id, raw_ui)
        ui_live_events = cls._normalize_ui_live_events(extension_id, raw_ui)

        return cls(
            id=extension_id,
            name=name.strip(),
            version=version.strip(),
            entrypoint=entrypoint,
            capabilities=cls._normalize_capabilities(extension_id, contributes.get("capabilities", [])),
            execution=execution,
            frame_delivery=frame_delivery,
            workers=workers,
            description=str(data.get("description", "") or ""),
            author=str(data.get("author", "") or ""),
            settings=settings,
            assets=cls._normalize_assets(extension_id, contributes.get("assets", {})),
            ui_components=ui_components,
            ui_pages=ui_pages,
            ui_live_events=ui_live_events,
            routes=cls._normalize_routes(extension_id, contributes.get("routes")),
            models=cls._normalize_entrypoint_ref(extension_id, "models", contributes.get("models")),
            event_handlers=cls._normalize_entrypoint_ref(extension_id, "event_handlers", contributes.get("event_handlers")),
            dependencies=dict(data.get("dependencies")) if isinstance(data.get("dependencies"), Mapping) else {},
            events=cls._normalize_events(extension_id, contributes.get("events", {})),
        )

    @staticmethod
    def _normalize_workers(extension_id: str, raw_workers: Any) -> str | int:
        """
        Validate the optional default worker-scaling policy.

        Supported values: ``"single"`` (1 shared worker), ``"per_camera"``
        (one worker per subscribed camera), or an integer ``1..16``.
        """
        if raw_workers is None:
            return "single"
        if isinstance(raw_workers, str):
            mode = raw_workers.strip().lower()
            if mode in {"single", "per_camera"}:
                return mode
            raise ValueError(
                f"Extension '{extension_id}': 'workers' must be 'single', 'per_camera', or an integer 1..16"
            )
        if isinstance(raw_workers, bool) or not isinstance(raw_workers, int) or not 1 <= raw_workers <= 16:
            raise ValueError(
                f"Extension '{extension_id}': 'workers' must be 'single', 'per_camera', or an integer 1..16"
            )
        return raw_workers

    @staticmethod
    def _normalize_capabilities(extension_id: str, capabilities: Any) -> tuple[str, ...]:
        """
        Validate and deduplicate declared capabilities.

        Args:
            extension_id: Extension identifier for error messages.
            capabilities: Raw capability list.

        Returns:
            Tuple of unique capability names.
        """
        if not isinstance(capabilities, list) or not all(
                isinstance(item, str) and item.strip() for item in capabilities
        ):
            raise ValueError(f"Extension '{extension_id}': 'capabilities' must be a list of strings")
        return tuple(dict.fromkeys(capabilities))

    @staticmethod
    def _normalize_assets(extension_id: str, raw_assets: Any) -> dict[str, tuple[str, ...]]:
        """
        Validate declared CSS/JS assets.

        Args:
            extension_id: Extension identifier for error messages.
            raw_assets: Raw assets mapping.

        Returns:
            Normalized assets mapping.
        """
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
                    raise ValueError(
                        f"Extension '{extension_id}': invalid {asset_type.upper()} asset path '{asset_path}'")

                if asset_path in normalized:
                    continue
                normalized.append(asset_path)
            assets[asset_type] = tuple(normalized)
        return assets

    @staticmethod
    def _normalize_ui(extension_id: str, raw_ui: Any) -> tuple[dict[str, str], ...]:
        """
        Validate declared Jinja UI components.

        Args:
            extension_id: Extension identifier for error messages.
            raw_ui: Raw ``ui`` object.

        Returns:
            Tuple of normalized component declarations.
        """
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
                raise ValueError(
                    f"Extension '{extension_id}': UI component '{component_id}' has an unsafe template path")

            if not isinstance(placement, str) or not _PLACEMENT_RE.fullmatch(placement):
                raise ValueError(f"Extension '{extension_id}': UI component '{component_id}' has an invalid placement")

            if placement not in SUPPORTED_UI_PLACEMENTS:
                raise ValueError(
                    f"Extension '{extension_id}': UI component '{component_id}' uses unsupported "
                    f"placement '{placement}'. Supported placements: "
                    f"{', '.join(sorted(SUPPORTED_UI_PLACEMENTS))}"
                )
            component_ids.add(component_id)
            ui_components.append({
                "id": component_id,
                "template": template,
                "placement": placement,
            })
        return tuple(ui_components)

    @staticmethod
    def _normalize_ui_pages(extension_id: str, raw_ui: Any) -> tuple[Mapping[str, str], ...]:
        """Validate optional standalone extension page declarations in ``ui.pages``."""
        if not isinstance(raw_ui, Mapping):
            return ()

        raw_pages = raw_ui.get("pages", [])
        if raw_pages is None:
            return ()
        if not isinstance(raw_pages, list):
            raise ValueError(f"Extension '{extension_id}': ui.pages must be a list")

        pages: list[dict[str, str]] = []
        page_ids: set[str] = set()
        for page in raw_pages:
            if not isinstance(page, Mapping):
                raise ValueError(f"Extension '{extension_id}': each UI page must be an object")

            page_id = page.get("id")
            title = page.get("title")
            path = page.get("path", "/")
            hint = page.get("hint", "")

            if not isinstance(page_id, str) or not _COMPONENT_ID_RE.fullmatch(page_id):
                raise ValueError(f"Extension '{extension_id}': UI page id is invalid")
            if page_id in page_ids:
                raise ValueError(f"Extension '{extension_id}': duplicate UI page id '{page_id}'")
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f"Extension '{extension_id}': UI page '{page_id}' requires a non-empty title")
            if not isinstance(path, str):
                raise ValueError(f"Extension '{extension_id}': UI page '{page_id}' path must be a string")

            normalized_path = path.strip() or "/"
            if not normalized_path.startswith("/") or "://" in normalized_path or "\\" in normalized_path:
                raise ValueError(f"Extension '{extension_id}': UI page '{page_id}' has an invalid path '{path}'")
            if any(part == ".." for part in normalized_path.split("/")):
                raise ValueError(f"Extension '{extension_id}': UI page '{page_id}' has an unsafe path '{path}'")

            page_ids.add(page_id)
            pages.append({
                "id": page_id,
                "title": title.strip(),
                "path": normalized_path,
                "hint": str(hint or "").strip(),
            })
        return tuple(pages)

    @staticmethod
    def _normalize_ui_live_events(extension_id: str, raw_ui: Any) -> bool:
        """
        Validate the optional ``ui.live_events`` opt-in flag.

        When True, events declared in ``contributes.events.publishes`` are
        forwarded to Socket.IO clients by ``ExtensionEventBridge``.
        """
        if not isinstance(raw_ui, Mapping):
            return False
        raw_flag = raw_ui.get("live_events", False)
        if not isinstance(raw_flag, bool):
            raise ValueError(f"Extension '{extension_id}': ui.live_events must be a boolean")
        return raw_flag

    @staticmethod
    def _normalize_routes(extension_id: str, routes: Any) -> str | None:
        """
        Validate the optional routes entry point reference.

        Args:
            extension_id: Extension identifier for error messages.
            routes: Raw routes reference.

        Returns:
            The normalized routes reference or None.
        """
        if routes is not None and (not isinstance(routes, str) or not _ENTRYPOINT_RE.fullmatch(routes)):
            raise ValueError(f"Extension '{extension_id}': 'routes' must use 'python.module:BlueprintOrFactory' syntax")
        return routes

    @staticmethod
    def _normalize_entrypoint_ref(extension_id: str, field_name: str, value: Any) -> str | None:
        """Validate an optional ``python.module:Attribute`` manifest reference."""
        if value is not None and (not isinstance(value, str) or not _ENTRYPOINT_RE.fullmatch(value)):
            raise ValueError(
                f"Extension '{extension_id}': '{field_name}' must use 'python.module:Attribute' syntax"
            )
        return value

    @staticmethod
    def _normalize_events(extension_id: str, raw_events: Any) -> dict[str, tuple[str, ...]]:
        """
        Validate the optional declarative event contract.

        Extensions can declare which fully qualified EventBus names they
        publish and subscribe to. Subscriptions support a trailing ``.*`` wildcard
        (for example ``counter.*``).

        Args:
            extension_id: Extension identifier for error messages.
            raw_events: Raw ``contributes.events`` object.

        Returns:
            Normalized ``{"publishes": (...), "subscribes": (...)}`` mapping.
        """
        if not isinstance(raw_events, Mapping):
            raise ValueError(f"Extension '{extension_id}': 'events' must be an object")
        unknown = sorted(set(raw_events) - {"publishes", "subscribes"})
        if unknown:
            raise ValueError(f"Extension '{extension_id}': unsupported events keys: {', '.join(unknown)}")
        result: dict[str, tuple[str, ...]] = {}
        for direction in ("publishes", "subscribes"):
            names = raw_events.get(direction, [])
            if not isinstance(names, list) or not all(
                    isinstance(item, str) and _EVENT_NAME_RE.fullmatch(item) for item in names
            ):
                raise ValueError(
                    f"Extension '{extension_id}': events.{direction} must be a list of "
                    f"dot-separated event names (trailing '.*' wildcard is allowed)"
                )
            if direction == "publishes" and any(item.endswith(".*") for item in names):
                raise ValueError(f"Extension '{extension_id}': events.publishes does not accept wildcards")
            result[direction] = tuple(dict.fromkeys(names))
        return result
