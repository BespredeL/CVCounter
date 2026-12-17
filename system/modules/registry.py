# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Discover local and installed CVCounter modules without importing their code."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from system.modules.manifest import ModuleManifest

ENTRY_POINT_GROUP = "cvcounter.modules"
EXTERNAL_MANIFEST_NAME = "cvcounter_module.json"


@dataclass(frozen=True)
class ModuleDescriptor:
    """A manifest plus its discovery origin; contains no imported module object."""

    manifest: ModuleManifest
    source: str
    location: str
    entry_point: str | None = None
    translations_dir: str | None = None
    translation_namespace: str | None = None
    assets_dir: str | None = None
    templates_dir: str | None = None


class ModuleRegistry:
    """
    Read module manifests from local folders and installed Python distributions.

    Discovery is deliberately code-free: finding a module never imports or executes
    its entry point. Actual loading happens only after an administrator enables it.
    """

    def __init__(
            self,
            module_dirs: Iterable[str | Path] = (),
            entry_point_group: str = ENTRY_POINT_GROUP,
    ) -> None:
        """
        Initialize the module registry.

        Args:
            module_dirs: The directories to search for modules.
            entry_point_group: The entry point group to search for modules.
        """
        self.module_dirs = tuple(Path(path).resolve() for path in module_dirs)
        self.entry_point_group = entry_point_group
        self._modules: dict[str, ModuleDescriptor] = {}
        self.discovery_errors: list[str] = []

    @property
    def modules(self) -> dict[str, ModuleDescriptor]:
        """
        Get the modules.

        Returns:
            The modules.
        """
        return dict(self._modules)

    def discover(self) -> dict[str, ModuleDescriptor]:
        """
        Discover the modules.

        Returns:
            The discovered modules.
        """
        discovered: dict[str, ModuleDescriptor] = {}
        self.discovery_errors = []
        for module_dir in self.module_dirs:
            if not module_dir.is_dir():
                continue
            for manifest_path in sorted(module_dir.glob("*/manifest.json")):
                try:
                    descriptor = self._read_local_manifest(manifest_path)
                    self._add_unique(discovered, descriptor)
                except Exception as exc:
                    self.discovery_errors.append(f"{manifest_path}: {exc}")

        try:
            entry_points = metadata.entry_points(group=self.entry_point_group)
        except Exception as exc:
            self.discovery_errors.append(f"Installed modules: {exc}")
            entry_points = ()

        for entry_point in entry_points:
            try:
                descriptor = self._read_external_manifest(entry_point)
                self._add_unique(discovered, descriptor)
            except Exception as exc:
                self.discovery_errors.append(f"Entry point '{entry_point.name}': {exc}")

        self._modules = discovered
        return self.modules

    @staticmethod
    def _add_unique(target: dict[str, ModuleDescriptor], descriptor: ModuleDescriptor) -> None:
        """
        Add a unique module descriptor to the target.

        Args:
            target: The target dictionary.
            descriptor: The module descriptor to add.
        """
        module_id = descriptor.manifest.id
        if module_id in target:
            raise ValueError(
                f"Duplicate CVCounter module id '{module_id}' "
                f"({target[module_id].location} and {descriptor.location})"
            )
        target[module_id] = descriptor

    @staticmethod
    def _load_manifest(path: Path) -> ModuleManifest:
        """
        Load a module manifest from a path.

        Args:
            path: The path to the manifest.

        Returns:
            The loaded module manifest.
        """
        try:
            with path.open("r", encoding="utf-8") as stream:
                raw = json.load(stream)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Cannot read module manifest '{path}': {exc}") from exc
        return ModuleManifest.from_dict(raw)

    def _read_local_manifest(self, path: Path) -> ModuleDescriptor:
        """
        Read a local module manifest from a path.

        Args:
            path: The path to the manifest.

        Returns:
            The read module descriptor.
        """
        manifest = self._load_manifest(path)
        if path.parent.name != manifest.id:
            raise ValueError(f"Module folder '{path.parent.name}' must match manifest id '{manifest.id}'")

        return ModuleDescriptor(
            manifest=manifest,
            source="local",
            location=str(path.parent),
            translations_dir=str(path.parent / "langs"),
            translation_namespace=manifest.id,
            assets_dir=str(path.parent / "assets"),
            templates_dir=str(path.parent / "templates"),
        )

    def _read_external_manifest(self, entry_point: metadata.EntryPoint) -> ModuleDescriptor:
        """
        Read an external module manifest from an entry point.

        Args:
            entry_point: The entry point.

        Returns:
            The read module descriptor.
        """
        if entry_point.dist is None:
            raise ValueError(f"Entry point '{entry_point.name}' has no distribution metadata")

        distribution = entry_point.dist
        manifest_path = Path(distribution.locate_file(EXTERNAL_MANIFEST_NAME))
        if not manifest_path.is_file():
            raise ValueError(
                f"Installed module '{entry_point.name}' is missing "
                f"'{EXTERNAL_MANIFEST_NAME}'"
            )

        manifest = self._load_manifest(manifest_path)
        if manifest.id != entry_point.name:
            raise ValueError(
                f"Entry point name '{entry_point.name}' does not match "
                f"manifest id '{manifest.id}'"
            )

        return ModuleDescriptor(
            manifest=manifest,
            source="external",
            location=distribution.metadata.get("Name", entry_point.name),
            entry_point=entry_point.value,
            translations_dir=str(distribution.locate_file("langs")),
            translation_namespace=manifest.id,
            assets_dir=str(manifest_path.parent / "assets"),
            templates_dir=str(manifest_path.parent / "templates"),
        )
