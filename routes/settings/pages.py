# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from flask import flash, redirect, render_template, request, url_for

from routes.settings import settings_bp
from system.auth import admin_required, generate_password_hash, is_admin_user, login_required
from system.__version__ import APP_VERSION
from system.extensions.core_events import publish_core_event
from system.utils.app_context import get_app_context, refresh_app_context
from system.utils.exception_handler import ConfigError, InvalidConfigError
from system.utils.i18n import trans as translate
from system.utils.telemetry import get_telemetry


@settings_bp.route('/settings')
@login_required
def settings() -> str:
    """
    Display the application settings page.

    Returns:
        str: Rendered HTML template with settings interface

    Note:
        This route requires authentication
    """
    context = get_app_context()
    config = context['config']
    available_models = []
    try:
        from system.utils.model_exporter import model_export_manager
        available_models = model_export_manager.list_model_artifacts() or []
    except Exception:
        available_models = []

    raw_config = config.read_config() or {}
    clean_config = {k: v for k, v in raw_config.items() if k not in ('onboarding', 'extensions')}

    return render_template(
        'settings.html',
        _config=clean_config,
        available_models=available_models,
        allow_web_control=config.get('server.allow_web_control', True),
        install_id=get_telemetry().install_id,
        extension_settings=(context.get('extension_manager').get_settings_ui(raw_config) if context.get('extension_manager') else {"global_fields": {}, "tabs": [], "extensions": [], "camera_fields": [], "camera_default_fields": [], "camera_fields_by_id": {}}),
    )


@settings_bp.route('/settings_save', methods=['POST'])
@admin_required
def settings_save():
    """
    Save application settings.

    Returns:
        Response: Redirect to settings page with flash message

    Note:
        This route requires admin privileges
    """
    context = get_app_context()
    config = context['config']

    form_data = {key: request.form.getlist(key)[-1] for key in request.form}
    active_tab = form_data.pop('_active_tab', None)

    # Retrieving users from a form and encrypting passwords
    for key in list(form_data.keys()):
        value = form_data[key]
        if key.startswith('users-') and key.endswith('-password'):
            username = key[len('users-'):-len('-password')]
            if value == '':
                existing = config.get(f'users.{username}.password')
                if existing is None:
                    raw_user = config.get(f'users.{username}')
                    existing = raw_user if isinstance(raw_user, str) else None
                if existing is None:
                    form_data.pop(key, None)
                else:
                    form_data[key] = existing
            else:
                form_data[key] = generate_password_hash(value)
        elif key.startswith('users-') and key.endswith('-role'):
            role = str(value).strip().lower()
            form_data[key] = 'admin' if role == 'admin' else 'user'
        elif key.startswith('users-'):
            username = key.removeprefix('users-')
            if value == '':
                existing = config.get(f'users.{username}')
                if existing is None:
                    form_data.pop(key, None)
                else:
                    form_data[key] = existing
            else:
                form_data[key] = generate_password_hash(value)

    # Saving updated form data to a configuration file
    previous_config = config.read_config()
    try:
        config.save_from_request(form_data)
    except (InvalidConfigError, ConfigError) as exc:
        flash(str(exc), 'danger')
        if active_tab:
            return redirect(url_for('settings.settings', _anchor=f'pills-{active_tab}'))
        return redirect(url_for('settings.settings'))

    refresh_app_context(context)
    if context.get('extension_manager'):
        extension_manager = context['extension_manager']
        extension_manager.configure(config.read_config())
        extension_errors = extension_manager.reconcile_enabled_state(previous_config)
        if extension_errors:
            from system.utils.logger import Logger
            details = "; ".join(f"{extension_id}: {message}" for extension_id, message in extension_errors.items())
            Logger().warning(f"Extension lifecycle sync warning: {details}")
            flash(translate('Some extensions could not be started or stopped: {details}', details=details), 'warning')
        publish_core_event(context, 'settings.changed', {'scope': 'global'})
        from system.services.counter_runtime import ensure_linked_counters_for_running
        ensure_linked_counters_for_running()

    # Re-apply telemetry settings after save
    get_telemetry().configure(config, runtime_context=context)
    get_telemetry().track('settings_saved')

    flash(translate('Settings saved'))
    if active_tab:
        return redirect(url_for('settings.settings', _anchor=f'pills-{active_tab}'))
    return redirect(url_for('settings.settings'))


@settings_bp.route('/system_info')
@login_required
def system_info() -> str:
    """
    Display system information page.

    Returns:
        str: Rendered HTML template with system information

    Note:
        This route requires authentication
    """
    from system.utils.utils import get_system_info

    telemetry = get_telemetry()
    sys_info = get_system_info()
    telemetry_status = telemetry.get_queue_status()
    context = get_app_context()
    config = context.get('config') if context else None
    allow_web_control = config.get('server.allow_web_control', True) if config else True
    return render_template(
        'system_info.html',
        sys_info=sys_info,
        app_version=APP_VERSION,
        install_id=telemetry.install_id,
        telemetry_enabled=telemetry.enabled,
        telemetry_last_send=telemetry_status.get('last_send'),
        telemetry_status=telemetry_status,
        allow_web_control=allow_web_control,
        can_install_packages=is_admin_user(),
    )
