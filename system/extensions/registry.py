# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Discover local and installed CVCounter extensions without importing their code."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from system.extensions.manifest import ExtensionManifest

ENTRY_POINT_GROUP = "cvcounter.extensions"
EXTERNAL_MANIFEST_NAME = "cvcounter_extension.json"


@dataclass(frozen=True)
class ExtensionDescriptor:
    """A manifest plus its discovery origin; contains no imported extension object."""

    manifest: ExtensionManifest
    source: str
    location: str
    entry_point: str | None = None
    translations_dir: str | None = None
    translation_namespace: str | None = None
    assets_dir: str | None = None
    templates_dir: str | None = None


class ExtensionRegistry:
    """
    Read extension manifests from local folders and installed Python distributions.

    Discovery is deliberately code-free: finding an extension never imports or executes
    its entry point. Actual loading happens only after an administrator enables it.
    """

    def __init__(
            self,
            extension_dirs: Iterable[str | Path] = (),
            entry_point_group: str = ENTRY_POINT_GROUP,
    ) -> None:
        """
        Initialize the extension registry.

        Args:
            extension_dirs: The directories to search for extensions.
            entry_point_group: The entry point group to search for extensions.
        """
        self.extension_dirs = tuple(Path(path).resolve() for path in extension_dirs)
        self.entry_point_group = entry_point_group
        self._extensions: dict[str, ExtensionDescriptor] = {}
        self.discovery_errors: list[str] = []

    @property
    def extensions(self) -> dict[str, ExtensionDescriptor]:
        """
        Get the extensions.

        Returns:
            The extensions.
        """
        return dict(self._extensions)

    def discover(self) -> dict[str, ExtensionDescriptor]:
        """
        Discover the extensions.

        Returns:
            The discovered extensions.
        """
        discovered: dict[str, ExtensionDescriptor] = {}
        self.discovery_errors = []
        for extension_dir in self.extension_dirs:
            if not extension_dir.is_dir():
                continue
            for manifest_path in sorted(extension_dir.glob("*/manifest.json")):
                try:
                    descriptor = self._read_local_manifest(manifest_path)
                    self._add_unique(discovered, descriptor)
                except Exception as exc:
                    self.discovery_errors.append(f"{manifest_path}: {exc}")

        try:
            entry_points = metadata.entry_points(group=self.entry_point_group)
        except Exception as exc:
            self.discovery_errors.append(f"Installed extensions: {exc}")
            entry_points = ()

        for entry_point in entry_points:
            try:
                descriptor = self._read_external_manifest(entry_point)
                self._add_unique(discovered, descriptor)
            except Exception as exc:
                self.discovery_errors.append(f"Entry point '{entry_point.name}': {exc}")

        self._extensions = discovered
        return self.extensions

    @staticmethod
    def _add_unique(target: dict[str, ExtensionDescriptor], descriptor: ExtensionDescriptor) -> None:
        """
        Add a unique extension descriptor to the target.

        Args:
            target: The target dictionary.
            descriptor: The extension descriptor to add.
        """
        extension_id = descriptor.manifest.id
        if extension_id in target:
            raise ValueError(
                f"Duplicate CVCounter extension id '{extension_id}' "
                f"({target[extension_id].location} and {descriptor.location})"
            )
        target[extension_id] = descriptor

    @staticmethod
    def _load_manifest(path: Path) -> ExtensionManifest:
        """
        Load an extension manifest from a path.

        Args:
            path: The path to the manifest.

        Returns:
            The loaded extension manifest.
        """
        try:
            with path.open("r", encoding="utf-8") as stream:
                raw = json.load(stream)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Cannot read extension manifest '{path}': {exc}") from exc
        return ExtensionManifest.from_dict(raw)

    def _read_local_manifest(self, path: Path) -> ExtensionDescriptor:
        """
        Read a local extension manifest from a path.

        Args:
            path: The path to the manifest.

        Returns:
            The read extension descriptor.
        """
        manifest = self._load_manifest(path)
        if path.parent.name != manifest.id:
            raise ValueError(f"Extension folder '{path.parent.name}' must match manifest id '{manifest.id}'")

        return ExtensionDescriptor(
            manifest=manifest,
            source="local",
            location=str(path.parent),
            translations_dir=str(path.parent / "langs"),
            translation_namespace=manifest.id,
            assets_dir=str(path.parent / "assets"),
            templates_dir=str(path.parent / "templates"),
        )

    def _read_external_manifest(self, entry_point: metadata.EntryPoint) -> ExtensionDescriptor:
        """
        Read an external extension manifest from an entry point.

        Args:
            entry_point: The entry point.

        Returns:
            The read extension descriptor.
        """
        if entry_point.dist is None:
            raise ValueError(f"Entry point '{entry_point.name}' has no distribution metadata")

        distribution = entry_point.dist
        manifest_path = Path(distribution.locate_file(EXTERNAL_MANIFEST_NAME))
        if not manifest_path.is_file():
            raise ValueError(
                f"Installed extension '{entry_point.name}' is missing "
                f"'{EXTERNAL_MANIFEST_NAME}'"
            )

        manifest = self._load_manifest(manifest_path)
        if manifest.id != entry_point.name:
            raise ValueError(
                f"Entry point name '{entry_point.name}' does not match "
                f"manifest id '{manifest.id}'"
            )

        return ExtensionDescriptor(
            manifest=manifest,
            source="external",
            location=distribution.metadata.get("Name", entry_point.name),
            entry_point=entry_point.value,
            translations_dir=str(distribution.locate_file("langs")),
            translation_namespace=manifest.id,
            assets_dir=str(manifest_path.parent / "assets"),
            templates_dir=str(manifest_path.parent / "templates"),
        )
