# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from flask import Response, flash, jsonify, redirect, request, url_for

from routes.settings import settings_bp
from system.auth import login_required
from system.utils.app_context import get_app_context
from system.utils.i18n import trans as translate
from system.utils.telemetry import get_telemetry
from system.utils.telemetry.schema import ALLOWED_CLIENT_EVENT_NAMES


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@settings_bp.route('/settings/telemetry/send', methods=['POST'])
@login_required
def telemetry_send():
    """
    Queue a manual telemetry diagnostic send.

    Returns:
        Redirect to the system info page
    """
    ok, message = get_telemetry().request_manual_send()
    if ok:
        flash(translate('Telemetry send queued'))
    else:
        flash(translate(message) if message else translate('Telemetry send failed'), 'error')
    return redirect(url_for('settings.system_info'))


@settings_bp.route('/settings/telemetry/download')
@login_required
def telemetry_download():
    """
    Download a local diagnostics JSON report.

    Returns:
        Response: JSON payload
    """
    payload = get_telemetry().export_json_bytes()
    return Response(
        payload,
        mimetype='application/json',
        headers={
            'Content-Disposition': 'attachment; filename=cvcounter-diagnostics.json',
        },
    )


@settings_bp.route('/settings/feedback', methods=['POST'])
@login_required
def feedback_send():
    """
    Handle user problem report or feedback submission.

    Returns:
        Response: Redirect to system info page with flash message
    """
    comment = request.form.get('comment', '').strip()
    email = request.form.get('email', '').strip()
    include_logs = bool(request.form.get('include_logs'))

    if not comment:
        flash(translate('Please enter a description of the problem or feedback.'), 'warning')
        return redirect(url_for('settings.system_info'))

    ok, message = get_telemetry().submit_feedback(
        comment=comment,
        email=email,
        include_logs=include_logs,
    )
    if ok:
        flash(translate('Thank you! Your feedback and diagnostics report have been sent.'), 'success')
    else:
        flash(translate(message) if message else translate('Feedback submission failed'), 'error')
    return redirect(url_for('settings.system_info'))


@settings_bp.route('/settings/system_doctor', methods=['GET'])
@login_required
def system_doctor():
    """
    Run comprehensive health and diagnostic checks and return JSON report.

    Returns:
        Response: JSON doctor report
    """
    context = get_app_context()
    report = get_telemetry().run_system_doctor(runtime_context=context)
    return jsonify(report)


@settings_bp.route('/api/telemetry/client-event', methods=['POST'])
def telemetry_client_event():
    """
    Ingest client-side errors and allowed events from browser frontend.

    Protected by enabled-check, per-IP rate limit, payload size limit, and event allowlist.
    """
    try:
        telemetry = get_telemetry()
        if not telemetry.enabled:
            return jsonify({'ok': True, 'ignored': 'disabled'}), 200

        client_ip = request.remote_addr or 'unknown'
        if not telemetry.allow_client_request(client_ip):
            return jsonify({'ok': False, 'error': 'rate_limited'}), 429

        # Enforce max body size to avoid flooding memory
        if request.content_length and request.content_length > 65536:
            return jsonify({'ok': False, 'error': 'payload_too_large'}), 413

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'ok': False, 'error': 'invalid_payload'}), 400

        event_type = str(data.get('type') or 'usage').strip()
        if event_type == 'error':
            error_data = data.get('error') if isinstance(data.get('error'), dict) else {}
            props = data.get('props') if isinstance(data.get('props'), dict) else {}
            telemetry.capture_client_error(
                message=str(error_data.get('message') or 'Client error'),
                url=str(props.get('page_path') or props.get('url') or ''),
                line=_safe_int(props.get('line'), 0),
                col=_safe_int(props.get('col'), 0),
                stack=str(error_data.get('stack') or ''),
                breadcrumbs=props.get('breadcrumbs'),
                error_type=str(error_data.get('type') or 'JavaScriptError'),
            )
            return jsonify({'ok': True}), 200

        name = str(data.get('name') or '').strip()
        if name not in ALLOWED_CLIENT_EVENT_NAMES:
            return jsonify({'ok': False, 'error': 'event_not_allowed'}), 400

        props = data.get('props') if isinstance(data.get('props'), dict) else {}
        telemetry.track(name, props)
        return jsonify({'ok': True}), 200
    except Exception:
        return jsonify({'ok': False}), 500
