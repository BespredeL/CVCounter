# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from __future__ import annotations

import os
import threading
import uuid

from system.utils.paths import resolve_project_path

from .constants import DEFAULT_LOG_PATH, _utc_now_iso


class FeedbackMixin:
    """Non-blocking user feedback reports delivered via a background thread."""

    def submit_feedback(
        self,
        comment: str,
        email: str = '',
        include_logs: bool = True,
    ) -> tuple[bool, str]:
        """
        Queue user feedback with optional logs and diagnostics without blocking
        the Flask HTTP request thread.
        """
        clean_comment = str(comment or '').strip()
        if not clean_comment:
            return False, 'Feedback comment cannot be empty'

        logs_content = ''
        if include_logs:
            log_path = resolve_project_path(DEFAULT_LOG_PATH) or DEFAULT_LOG_PATH
            try:
                if os.path.isfile(log_path):
                    with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                        lines = f.readlines()
                    logs_content = ''.join(lines[-80:])
            except Exception as e:
                logs_content = f'Error reading logs: {e}'

        with self._lock:
            recent_count = len(self._recent_events)

        item = {
            'id': str(uuid.uuid4()),
            'ts': _utc_now_iso(),
            'type': 'feedback',
            'name': 'user_feedback',
            'feedback': {
                'comment': clean_comment,
                'email': str(email or '').strip(),
                'logs': logs_content,
            },
            'props': {
                'recent_events_count': recent_count,
            },
        }

        normalized = self._normalize_event(item)
        with self._lock:
            self._recent_events.append(normalized)

        thread = threading.Thread(
            target=self._send_feedback_async,
            args=(normalized,),
            name='TelemetryFeedbackSend',
            daemon=True,
        )
        thread.start()
        return True, 'Feedback queued for delivery'

    def _send_feedback_async(self, normalized: dict) -> None:
        """Send feedback in the background; spill to disk queue if delivery fails."""
        try:
            report = self._build_batch([normalized], mode='feedback')
            result = self._post_batch(report)
            self._write_last_send(result, 'feedback', event_count=1)
            if not result.ok:
                self._spill_events([normalized])
        except Exception as exc:
            self._log_local(f'Telemetry feedback send failed: {exc}')
            try:
                self._spill_events([normalized])
            except Exception:
                pass
