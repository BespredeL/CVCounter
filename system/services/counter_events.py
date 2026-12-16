# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Socket.IO-backed implementation of the counter event sink."""

from __future__ import annotations

from system.managers.notification_manager import NotificationManager


class NotificationEventSink:
    """
    Maps counter events onto the Socket.IO event names the browser listens to.

    The counter emits `{location}_count` for live counts, `{name}_event` for
    status changes and `{location}_notification` for toasts; those suffixes are
    added by NotificationManager and must not change.
    """

    def __init__(self, notifier: NotificationManager) -> None:
        """
        Initialize the NotificationEventSink.

        Args:
            notifier (NotificationManager): Already configured notifier for one location.

        Returns:
            None
        """
        self.notifier = notifier

    def notify(self, message: str, kind: str) -> None:
        """
        Push a toast-style message to the UI.

        Args:
            message (str): The message to push.
            kind (str): The kind of message to push.

        Returns:
            None
        """
        self.notifier.notify(message, kind)

    def status(self, state: str) -> None:
        """
        Report a lifecycle state for this counter's location.

        Args:
            state (str): The state to report.

        Returns:
            None
        """
        self.notifier.event('counter_status', {'status': state, 'location': self.notifier.location})

    def counts(self, payload: dict) -> None:
        """
        Broadcast a live counts payload for this counter's location.

        Args:
            payload (dict): The payload to broadcast.

        Returns:
            None
        """
        self.notifier.emit(f'{self.notifier.location}_count', payload)
