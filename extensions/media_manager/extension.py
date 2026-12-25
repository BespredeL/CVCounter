# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Minimal idle worker for the Media Manager UI extension."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from system.extensions.contracts import ExtensionContext


class MediaManagerExtension:
    """UI/route-only extension that keeps a lightweight idle worker."""

    def __init__(self) -> None:
        self.context: ExtensionContext | None = None

    def initialize(self, context: ExtensionContext) -> None:
        self.context = context

    def run(self, stop_event: Any, emit: Callable[[dict[str, Any]], None]) -> None:
        emit({"type": "ready"})
        while not stop_event.is_set():
            stop_event.wait(1.0)

    def stop(self) -> None:
        pass

    def shutdown(self) -> None:
        pass
