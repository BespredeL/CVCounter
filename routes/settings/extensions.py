# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Session endpoints for extension status and worker control."""

from flask import current_app, jsonify, request

from routes.settings import settings_bp
from system.auth import admin_required, login_required
from system.utils.app_context import get_app_context
from system.utils.i18n import trans as translate
from system.utils.logger import Logger


def _manager():
    """
    Return the extension manager or None when the runtime is not ready.

    Returns:
        ExtensionManager | None: The manager from the application context.
    """
    context = get_app_context()
    return context.get('extension_manager') if context else None


def _public_extension(extension: dict, frame_stats: dict | None = None) -> dict:
    """
    Keep the fields the system information page is allowed to show.

    Args:
        extension: One record from ExtensionManager.list_extensions.
        frame_stats: Optional frame broker stats for this extension.

    Returns:
        dict: Public extension status.
    """
    extension_id = extension.get('id')
    status_endpoint = f"extension_{extension_id}.status"
    status_url = None
    if extension_id and status_endpoint in current_app.view_functions:
        status_url = f"/extensions/{extension_id}/status"

    return {
        'id': extension_id,
        'name': extension.get('name'),
        'version': extension.get('version'),
        'description': extension.get('description') or '',
        'author': extension.get('author') or '',
        'capabilities': extension.get('capabilities', []),
        'execution': extension.get('execution'),
        'frame_delivery': extension.get('frame_delivery'),
        'workers': extension.get('workers', 'single'),
        'active_workers': extension.get('active_workers', 0),
        'ui_live_events': bool(extension.get('ui_live_events', False)),
        'enabled': extension.get('enabled', False),
        'status': extension.get('status', 'discovered'),
        'error': extension.get('error') or '',
        'settings_error': extension.get('settings_error') or '',
        'route_error': extension.get('route_error') or '',
        'frame_stats': frame_stats,
        'status_url': status_url,
        'dependencies': extension.get('dependencies'),
    }


def _error(code: str, message: str, status: int):
    """
    Build a JSON error response.

    Args:
        code: Stable error code.
        message: Human-readable message.
        status: HTTP status.

    Returns:
        Response: JSON error.
    """
    return jsonify({
        'success': False,
        'error': {'code': code, 'message': message},
    }), status


def _timeout_from_body() -> tuple[float | None, object]:
    """
    Read an optional stop timeout from the JSON body.

    Returns:
        tuple: (timeout, None) or (None, error response).
    """
    body = request.get_json(silent=True) or {}
    timeout = body.get('timeout', 5.0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= float(timeout) <= 60:
        return None, _error('invalid_payload', translate('Timeout must be between 0 and 60 seconds'), 400)
    return float(timeout), None


@settings_bp.route('/settings/api/extensions/status', methods=['GET'])
@login_required
def api_extensions_status():
    """
    Return the current runtime status of discovered extensions.

    This endpoint does not start, stop, or reconfigure extensions.
    """
    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)

    try:
        all_frame_stats = extension_manager.frame_stats()
        extensions = [
            _public_extension(extension, frame_stats=all_frame_stats.get(extension.get('id')))
            for extension in extension_manager.list_extensions()
        ]
        return jsonify({
            'success': True,
            'data': {
                'extensions': extensions,
                'total': len(extensions),
            },
        })
    except Exception:
        Logger().error('Failed to retrieve extension runtime statuses')
        Logger().log_exception()
        return _error('extension_status_error', translate('Failed to retrieve extension statuses'), 500)


@settings_bp.route('/settings/api/extensions/<string:extension_id>/start', methods=['POST'])
@admin_required
def api_extension_start(extension_id: str):
    """
    Start an enabled extension without restarting the application.
    """
    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)
    try:
        extension_manager.start_extension(extension_id)
    except KeyError:
        return _error('not_found', translate('Unknown extension'), 404)
    except ValueError as exc:
        return _error('extension_validation_failed', str(exc), 400)
    except RuntimeError as exc:
        return _error('extension_conflict', str(exc), 409)
    except Exception:
        Logger().error(f"Failed to start extension '{extension_id}'")
        Logger().log_exception()
        return _error('extension_start_failed', translate('Extension could not be started'), 500)
    from system.services.counter_runtime import ensure_linked_counters_for_running
    ensure_linked_counters_for_running()
    return jsonify({'success': True, 'data': {'id': extension_id, 'status': 'starting'}}), 202


@settings_bp.route('/settings/api/extensions/<string:extension_id>/stop', methods=['POST'])
@admin_required
def api_extension_stop(extension_id: str):
    """
    Stop an extension worker and leave it enabled.
    """
    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)
    timeout, timeout_error = _timeout_from_body()
    if timeout_error is not None:
        return timeout_error
    try:
        stopped = extension_manager.stop_extension(extension_id, timeout=timeout)
    except KeyError:
        return _error('not_found', translate('Unknown extension'), 404)
    if not stopped:
        return _error('extension_stop_timeout', translate('Extension did not stop within the requested timeout'), 409)
    return jsonify({'success': True, 'data': {'id': extension_id, 'status': 'stopped'}})


@settings_bp.route('/settings/api/extensions/<string:extension_id>/restart', methods=['POST'])
@admin_required
def api_extension_restart(extension_id: str):
    """
    Stop and start an enabled extension without restarting the application.
    """
    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)
    timeout, timeout_error = _timeout_from_body()
    if timeout_error is not None:
        return timeout_error
    try:
        extension_manager.restart_extension(extension_id, timeout=timeout)
    except KeyError:
        return _error('not_found', translate('Unknown extension'), 404)
    except ValueError as exc:
        return _error('extension_validation_failed', str(exc), 400)
    except RuntimeError as exc:
        return _error('extension_conflict', str(exc), 409)
    except Exception:
        Logger().error(f"Failed to restart extension '{extension_id}'")
        Logger().log_exception()
        return _error('extension_restart_failed', translate('Extension could not be restarted'), 500)
    from system.services.counter_runtime import ensure_linked_counters_for_running
    ensure_linked_counters_for_running()
    return jsonify({'success': True, 'data': {'id': extension_id, 'status': 'starting'}}), 202


@settings_bp.route('/settings/api/extensions/<string:extension_id>/dependencies/status', methods=['GET'])
@login_required
def api_extension_dependencies_status(extension_id: str):
    """Return dependency check and background pip install job status for one extension."""
    from system.extensions.dependencies import dependency_installer, inspect_dependencies

    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)
    descriptor = extension_manager.get(extension_id)
    if descriptor is None:
        return _error('not_found', translate('Unknown extension'), 404)
    return jsonify({
        'success': True,
        'data': {
            'id': extension_id,
            'dependencies': inspect_dependencies(descriptor),
            'job': dependency_installer.status(extension_id),
        },
    })


@settings_bp.route('/settings/api/extensions/<string:extension_id>/dependencies/install', methods=['POST'])
@admin_required
def api_extension_dependencies_install(extension_id: str):
    """Start background installation of an extension's requirements.txt."""
    from system.extensions.dependencies import dependency_installer

    extension_manager = _manager()
    if extension_manager is None:
        return _error('extensions_unavailable', translate('Extension manager is unavailable'), 503)
    descriptor = extension_manager.get(extension_id)
    if descriptor is None:
        return _error('not_found', translate('Unknown extension'), 404)
    ok, error_msg = dependency_installer.start_install(extension_id, descriptor)
    if not ok:
        return _error('dependencies_install_error', error_msg or 'Could not start install', 400)
    return jsonify({
        'success': True,
        'data': {
            'id': extension_id,
            'job': dependency_installer.status(extension_id),
        },
    }), 202
