# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Vocabulary the counting core uses to talk to the web and storage layers."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CountingEventSink(Protocol):
    """
    Outward events of a running counter.

    The core never names a transport; the production implementation maps these
    onto Socket.IO event names already consumed by the browser.
    """

    def notify(self, message: str, kind: str) -> None:
        """
        Push a toast-style message to the UI.

        Args:
            message (str): The message to push.
            kind (str): The kind of message.

        Returns:
            None
        """
        ...

    def status(self, state: str) -> None:
        """
        Report a lifecycle state such as started, stopped, paused, error, collection.

        Args:
            state (str): The state to report.

        Returns:
            None
        """
        ...

    def counts(self, payload: dict) -> None:
        """
        Broadcast a live counts payload.

        Args:
            payload (dict): The payload to broadcast.

        Returns:
            None
        """
        ...


@runtime_checkable
class CountStore(Protocol):
    """
    Persistence of counter results.

    Counting methods take the same keyword arguments as DatabaseManager; only
    ``get_current`` differs, because the core wants the record already
    serialized rather than as an ORM object.
    """

    def get_current(self, location: str) -> dict | None:
        """
        Active record for a location, already serialized for the UI.

        Args:
            location (str): The location to get the current record for.

        Returns:
            dict | None: The current record.
        """
        ...

    def save_result(self, **kwargs) -> bool:
        """
        Persist the accumulated counts for a location.

        Args:
            kwargs (dict): The keyword arguments to save the result for.

        Returns:
            bool: True if the result was saved successfully.
        """
        ...

    def save_part_result(self, **kwargs) -> bool:
        """
        Append a partial (current-batch) result for a location.

        Args:
            kwargs (dict): The keyword arguments to save the partial result for.

        Returns:
            bool: True if the partial result was saved successfully.
        """
        ...

    def close_current(self, location: str, class_counts: list | dict | None = None) -> bool:
        """
        Close the active record for a location.

        Args:
            location (str): The location to close the current record for.
            class_counts (list | dict | None): The class counts to close the current record for.

        Returns:
            bool: True if the current record was closed successfully.
        """
        ...

    def close(self) -> None:
        """
        Release the underlying connection.

        Returns:
            None
        """
        ...
