# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Read-only API endpoints for extension monitoring."""

from flask import jsonify
from routes.settings import settings_bp
from system.auth import login_required
from system.utils.app_context import get_app_context


@settings_bp.route('/settings/api/extensions/status', methods=['GET'])
@login_required
def api_extensions_status():
    """
    Return the current runtime status of discovered extensions.

    This endpoint is strictly read-only:
    - Does not start or stop extensions.
    - Does not modify extension configuration.
    - Does not interact with frame delivery or object counters.
    """
    context = get_app_context()
    extension_manager = context.get('extension_manager') if context else None

    if extension_manager is None:
        return jsonify({
            'success': False,
            'error': {
                'code': 'extensions_unavailable',
                'message': 'Extension manager is unavailable',
            },
        }), 503

    try:
        extensions = extension_manager.list_extensions()

        # Expose only fields required by the monitoring interface.
        # In particular, do not expose internal filesystem paths.
        public_extensions = [
            {
                'id': extension.get('id'),
                'name': extension.get('name'),
                'version': extension.get('version'),
                'api_version': extension.get('api_version'),
                'capabilities': extension.get('capabilities', []),
                'execution': extension.get('execution'),
                'frame_delivery': extension.get('frame_delivery'),
                'enabled': extension.get('enabled', False),
                'status': extension.get('status', 'discovered'),
            }
            for extension in extensions
        ]

        return jsonify({
            'success': True,
            'data': {
                'extensions': public_extensions,
                'total': len(public_extensions),
            },
        })

    except Exception:
        from system.utils.logger import Logger

        Logger().error('Failed to retrieve extension runtime statuses')
        Logger().log_exception()

        return jsonify({
            'success': False,
            'error': {
                'code': 'extension_status_error',
                'message': 'Failed to retrieve extension statuses',
            },
        }), 500
