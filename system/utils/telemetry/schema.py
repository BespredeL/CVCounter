# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Telemetry Schema v2 event definitions and allowlists."""

from __future__ import annotations

# High-frequency view/action events folded into periodic `feature_usage_summary`
USAGE_COUNTER_EVENTS: frozenset[str] = frozenset({
    'reports_view',
    'datasets_view',
    'report_created',
    'counter_batch_reset',
    'api_counter_batch_reset',
    'settings_saved',
})

# High-frequency stream state transitions folded into `stream_health_window`
STREAM_HEALTH_EVENTS: frozenset[str] = frozenset({
    'stream_lost',
    'stream_reconnected',
})

# Event names accepted from the unauthenticated browser endpoint
ALLOWED_CLIENT_EVENT_NAMES: frozenset[str] = frozenset({
    'client_javascript_error',
    'client_ui_error',
    'client_perf',
    'client_action',
})

# Known schema v2 event names (used for documentation/validation)
KNOWN_EVENTS: frozenset[str] = frozenset({
    'app_started',
    'app_stopped',
    'app_heartbeat',
    'server_restarting',
    'startup_failed',
    'counter_started',
    'counter_stopped',
    'counter_reset',
    'stream_performance',
    'stream_health_window',
    'stream_lost',
    'stream_reconnected',
    'resource_snapshot',
    'feature_usage_summary',
    'doctor_summary',
    'delivery_failure',
    'spill_failure',
    'training_started',
    'training_finished',
    'training_failed',
    'training_cancelled',
    'model_exported',
    'extension_event',
    'user_feedback',
    'uncaught_exception',
    'logged_error',
    'client_javascript_error',
}) | USAGE_COUNTER_EVENTS | ALLOWED_CLIENT_EVENT_NAMES
