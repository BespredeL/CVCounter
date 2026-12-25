# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Bootstrap: build the Flask app, its Socket.IO server and the shared runtime context."""

import os
import signal
import sys
import threading
from datetime import timedelta
from threading import Lock
from typing import Any
from flask import Flask
from flask_socketio import SocketIO
from jinja2 import ChoiceLoader, FileSystemLoader, PrefixLoader

from system.auth import auth_enabled, get_authenticated_username, is_admin_user, setup_auth
from system.managers.config_manager import init_config
from system.managers.database_manager import DatabaseManager
from system.core.object_counter import ObjectCounter
from system.managers.thread_manager import ThreadManager
from system.runtime import AppRuntime
from system.extensions.events.socket_bridge import ExtensionEventBridge
from system.extensions.manager import ExtensionManager
from system.extensions.registry import ExtensionRegistry
from system.utils.dates import format_date, is_date
from system.utils.i18n import load_translations, trans as translate
from system.utils.paths import resolve_sqlite_uri
from system.utils.utils import slug, system_check, should_run_startup_system_check
from system.db.models.base_model import TablePrefixBase
from routes import counters_bp, reports_bp, settings_bp, main_bp, datasets_bp, api_v1_bp


# --------------------------------------------------------------------------------
# Application Factory
# --------------------------------------------------------------------------------

def _normalize_socketio_transports(transports, async_mode: str) -> list[str]:
    """
    Ensure Socket.IO transports work with the selected async mode.

    Werkzeug's development server (threading mode) requires HTTP long-polling
    for the Engine.IO handshake; websocket-only fails with write() before start_response.

    Args:
        transports (list[str]): The list of transports to normalize
        async_mode (str): The async mode to use

    Returns:
        list[str]: The normalized list of transports
    """
    if not transports:
        normalized = ["polling", "websocket"]
    elif isinstance(transports, str):
        normalized = [transports]
    else:
        normalized = list(transports)

    if async_mode == "threading" and "polling" not in normalized:
        from system.utils.logger import Logger
        Logger().warning(
            "server.socketio_transports is websocket-only; adding 'polling' "
            "for compatibility with the built-in Werkzeug server"
        )
        normalized = ["polling", *normalized]

    return normalized


def create_app(config_path: str = "config/config.json", test_config: dict = None):
    """
    Application factory function.
    
    Creates and configures the Flask application instance.
    
    Args:
        config_path (str): Path to configuration file. Defaults to "config/config.json".
        test_config (dict): Optional test configuration to override defaults.
    
    Returns:
        tuple: (Flask app instance, SocketIO instance, application context dict)
    """

    # Init config with error handling
    try:
        _config = init_config(config_path)
    except Exception as e:
        from system.utils.logger import Logger
        logger = Logger()
        logger.error(f"Failed to initialize configuration: {e}")
        logger.log_exception()
        raise

    # System check (once per server start; skip werkzeug reloader parent)
    try:
        if _config.get("general.system_check", False) and should_run_startup_system_check():
            system_check()
    except Exception as e:
        from system.utils.logger import Logger
        logger = Logger()
        logger.warning(f"System check failed: {e}")
        # Continue even if system check fails

    # Generate and save secret key if not set
    if not _config.get("server.secret_key"):
        secret_key = os.urandom(40).hex()
        _config.set("server.secret_key", secret_key)
        _config.save_config()

    # General settings
    locations = list(_config.get("detections", {}).keys())
    locations_dict = dict([(k, v['label']) for k, v in _config.get("detections", {}).items()])

    # Start Flask. The name and root stay the ones app.py used: this module lives in
    # system/, so without root_path templates/ and static/ would be looked for there.
    _app = Flask('app', root_path=str(_config.project_root))

    # Apply test config if provided
    if test_config:
        _app.config.update(test_config)
    else:
        # Config Flask
        _app.config['SECRET_KEY'] = _config.get("server.secret_key")
        _app.config["TEMPLATES_AUTO_RELOAD"] = True
        _app.config['SESSION_COOKIE_HTTPONLY'] = True
        _app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
        _app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=14)

    # Configure Socket.IO
    allowed_origins = _config.get("server.allowed_origins", "*")
    async_mode = _config.get("server.socketio_async_mode", "threading")
    socketio_transports = _normalize_socketio_transports(
        _config.get("server.socketio_transports", ["polling", "websocket"]),
        async_mode,
    )
    socketio_upgrade = _config.get("server.socketio_upgrade", True)

    _socketio = SocketIO(
        _app,
        async_mode=async_mode,
        cors_allowed_origins=allowed_origins,
        transports=socketio_transports,
        ping_interval=25,
        ping_timeout=60,
    )

    # Auth (session-based; users live in config)
    users = _config.get("users", {})

    # Set table prefix
    TablePrefixBase.set_table_prefix(_config.get("db.prefix", ""))

    # Start DB
    db_uri = _config.get("db.uri") or "sqlite:///:memory:"
    db_uri = resolve_sqlite_uri(db_uri, _config.project_root)
    _db_manager = DatabaseManager(uri=db_uri, prefix=_config.get("db.prefix"))

    # Init objects
    _object_counters: dict[str, ObjectCounter] = {}
    _thread_manager: ThreadManager = ThreadManager()
    _extension_registry = ExtensionRegistry([os.path.join(_config.project_root, 'extensions')])
    _extension_manager = ExtensionManager(_extension_registry, _config.read_config())
    _extension_manager.set_db_manager(_db_manager)
    try:
        _extension_manager.discover()
        for discovery_error in _extension_registry.discovery_errors:
            from system.utils.logger import Logger
            Logger().warning(f"Extension skipped during discovery: {discovery_error}")
        for extension_id, settings_error in _extension_manager.settings_registry.settings_errors.items():
            from system.utils.logger import Logger
            Logger().warning(f"Extension '{extension_id}' settings schema rejected: {settings_error}")
        _extension_config = _config.read_config()
        _enabled_extension_ids = {
            extension_id
            for extension_id, extension_config in _extension_config.get("extensions", {}).items()
            if isinstance(extension_config, dict) and extension_config.get("enabled") is True
        }
        for extension_id, model_error in _extension_manager.register_extension_models(
                _enabled_extension_ids
        ).items():
            from system.utils.logger import Logger
            Logger().warning(f"Extension '{extension_id}' database models failed: {model_error}")
        for extension_id, handler_error in _extension_manager.register_extension_event_handlers(
                _enabled_extension_ids
        ).items():
            from system.utils.logger import Logger
            Logger().warning(f"Extension '{extension_id}' event handlers failed: {handler_error}")
        for settings_error in _extension_manager.validate_settings(
                _extension_config, extension_ids=_enabled_extension_ids
        ):
            from system.utils.logger import Logger
            Logger().warning(f"Extension configuration warning: {settings_error}")
        if should_run_startup_system_check():
            for extension_id, start_error in _extension_manager.start_enabled_extensions().items():
                from system.utils.logger import Logger
                Logger().warning(f"Extension '{extension_id}' auto-start failed: {start_error}")
    except Exception as e:
        # Extension discovery must never prevent the core counter from starting.
        from system.utils.logger import Logger
        Logger().warning(f"Extension discovery failed: {e}")

    # Extension-owned templates are loaded under an isolated namespace:
    # extension_ui/<extension_id>/<relative-template>. Core templates always remain
    # the fallback and cannot be shadowed by an extension.
    extension_template_loaders = {
        extension_id: FileSystemLoader(template_dir)
        for extension_id, template_dir in _extension_manager.template_directories().items()
    }
    if extension_template_loaders:
        _app.jinja_loader = ChoiceLoader([
            PrefixLoader({"extension_ui": PrefixLoader(extension_template_loaders, delimiter="/")}, delimiter="/"),
            _app.jinja_loader,
        ])

    _lock: Lock = Lock()

    # Store in application context (accessible via current_app.extensions['runtime'])
    app_context = AppRuntime(
        config=_config,
        locations=locations,
        locations_dict=locations_dict,
        db_manager=_db_manager,
        object_counters=_object_counters,
        thread_manager=_thread_manager,
        extension_manager=_extension_manager,
        lock=_lock,
        users=users,
        socketio=_socketio,
        socketio_transports=socketio_transports,
        socketio_upgrade=socketio_upgrade,
    )

    # Readers still reach it as current_app.config['APP_CONTEXT'] until they are
    # moved onto the typed object; both names point at the same instance.
    _app.extensions['runtime'] = app_context
    _app.config['APP_CONTEXT'] = app_context

    # Telemetry (opt-in; no-op when disabled)
    from system.utils.telemetry import get_telemetry
    telemetry = get_telemetry()
    telemetry.configure(_config, runtime_context=app_context)
    telemetry.track('app_started')

    # Register template filters and globals
    register_template_helpers(_app, app_context)

    # Setup authentication (session cookies; users from config)
    setup_auth(app_context, app=_app)

    # Register blueprints
    register_blueprints(_app, _extension_manager)

    # Register error handlers
    register_error_handlers(_app, app_context)

    # Register signal handlers
    register_signal_handlers(app_context)

    # Forward extension worker events to Socket.IO clients in real time.
    app_context.extension_event_bridge = ExtensionEventBridge(_extension_manager, _socketio)
    app_context.extension_event_bridge.start()

    return _app, _socketio, app_context


def register_template_helpers(app: Flask, context: dict):
    """
    Register template filters and globals.

    Args:
        app (Flask): Flask application instance
        context (dict): Application context dictionary

    Returns:
        None
    """

    config = context['config']
    thread_manager = context['thread_manager']
    object_counters = context['object_counters']

    @app.template_filter('slug')
    def _slug(string: str) -> str:
        """
        Convert a string to a URL-friendly slug.

        Args:
            string (str): Input string

        Returns:
            str: URL-friendly slug
        """
        if not string:
            return ""
        return slug(string)

    @app.template_filter('is_date')
    def _is_date(value: Any) -> bool:
        """
        Return True when value is a date, a datetime, or a string of either.

        Args:
            value (Any): Value to check

        Returns:
            bool: True if the value represents a date or a datetime
        """
        return is_date(value)

    @app.template_filter('format_date')
    def _format_date(value: Any, fmt: str | None = None) -> str:
        """
        Format a date or datetime. A string that parses as one is accepted.

        Args:
            value (Any): Date, datetime, or string
            fmt (str | None): Optional strftime pattern

        Returns:
            str: Formatted value
        """
        return format_date(value, fmt)

    @app.template_global()
    def trans(string: str, **kwargs: dict) -> str:
        """
        Translate a string using the configured language.

        Args:
            string (str): Input string
            **kwargs (dict): Additional keyword arguments

        Returns:
            str: Translated string
        """
        return translate(string, **kwargs)

    @app.template_global()
    def counter_status(key: str) -> str:
        """
        Get the current status of a counter.

        Args:
            key (str): Counter key

        Returns:
            str: Counter status ('stopped', 'collection', 'paused', 'running')
        """
        if key not in thread_manager.threads:
            return 'stopped'
        if key not in object_counters:
            return 'stopped'
        if object_counters[key].is_pause():
            return 'paused'
        if getattr(object_counters[key], 'preview_mode', False):
            return 'collection'
        return 'running'

    @app.template_global()
    def counter_status_class(key: str) -> str:
        """
        Get the CSS class for a counter's status.

        Args:
            key (str): Counter key

        Returns:
            str: CSS class
        """
        if key not in thread_manager.threads:
            return 'secondary'
        if key not in object_counters:
            return 'secondary'
        if getattr(object_counters[key], 'preview_mode', False):
            return 'info'
        if object_counters[key].is_pause():
            return 'warning'
        return 'success'

    @app.context_processor
    def utility_processor() -> dict:
        """
        Add global variables to all template contexts.

        Returns:
            dict: Global variables
        """
        lang = config.get('general.default_language', 'ru')

        return dict(
            config=config,
            translations=load_translations(lang or 'ru', extension_dirs=context['extension_manager'].translation_dirs()),
            extension_assets=context['extension_manager'].frontend_assets() if context.get('extension_manager') else [],
            extension_ui_components=context['extension_manager'].ui_components() if context.get('extension_manager') else {},
            extension_ui_pages=context['extension_manager'].ui_pages() if context.get('extension_manager') else [],
            extension_is_enabled_for_camera=(
                context['extension_manager'].is_enabled_for_camera
                if context.get('extension_manager')
                else (lambda _ext_id, _cam_id: False)
            ),
            socketio_transports=context.get('socketio_transports', ['polling', 'websocket']),
            socketio_upgrade=context.get('socketio_upgrade', True),
            auth_enabled=auth_enabled(),
            auth_user=get_authenticated_username(),
            is_admin=is_admin_user(),
        )


def register_blueprints(app: Flask, extension_manager: ExtensionManager | None = None):
    """
    Register all application blueprints.

    Args:
        app (Flask): Flask application instance
        extension_manager (ExtensionManager, optional): Extension manager for extension routes

    Returns:
        None
    """
    app.register_blueprint(main_bp)
    app.register_blueprint(counters_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(datasets_bp)
    app.register_blueprint(api_v1_bp)
    if extension_manager is not None:
        route_errors = extension_manager.register_blueprints(app)
        for extension_id, error in route_errors.items():
            from system.utils.logger import Logger
            Logger().warning(f"Extension '{extension_id}' routes skipped: {error}")


def register_error_handlers(app: Flask, context: dict):
    """
    Register error handlers for the application.

    Args:
        app (Flask): Flask application instance
        context (dict): Application context dictionary

    Returns:
        None
    """
    from flask import render_template, request
    from system.utils.logger import Logger
    from system.utils.exception_handler import (
        BaseError,
        ConfigError,
        ConfigNotFoundError,
        InvalidConfigError,
        VideoStreamError
    )
    from system.detection.exceptions import DetectionError

    logger = Logger()

    def _telemetry_capture(exc) -> None:
        try:
            from system.utils.telemetry import get_telemetry
            get_telemetry().capture_exception(exc)
        except Exception:
            pass

    from flask import jsonify
    from werkzeug.exceptions import HTTPException

    def _is_api_request() -> bool:
        return request.path.startswith('/api/v1')

    @app.errorhandler(400)
    def bad_request(error):
        """Handle 400 Bad Request errors."""
        desc = error.description if hasattr(error, 'description') else str(error)
        logger.warning(f"Bad Request: {request.url} - {desc}")
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'bad_request', 'message': desc}}), 400
        return render_template('errors/400.html', error=error), 400

    @app.errorhandler(401)
    def unauthorized(error):
        """Handle 401 Unauthorized errors."""
        desc = error.description if hasattr(error, 'description') else "Unauthorized"
        logger.warning(f"Unauthorized access attempt: {request.url}")
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'unauthorized', 'message': desc}}), 401
        return render_template('errors/401.html', error=error), 401

    @app.errorhandler(403)
    def forbidden(error):
        """Handle 403 Forbidden errors."""
        desc = error.description if hasattr(error, 'description') else "Forbidden"
        logger.warning(f"Forbidden access: {request.url} - {desc}")
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'forbidden', 'message': desc}}), 403
        return render_template('errors/403.html', error=error), 403

    @app.errorhandler(404)
    def not_found(error):
        """Handle 404 Not Found errors."""
        logger.debug(f"Page not found: {request.url}")
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'not_found', 'message': 'Endpoint not found'}}), 404
        return render_template('errors/404.html', error=error), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        """Handle 500 Internal Server Error."""
        logger.error(f"Internal Server Error: {request.url} - {str(error)}")
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'internal_server_error', 'message': str(error)}}), 500
        return render_template('errors/500.html', error=error), 500

    @app.errorhandler(ConfigNotFoundError)
    def config_not_found_error(error):
        """Handle configuration file not found errors."""
        logger.error(f"Configuration error: {error.message}")
        _telemetry_capture(error)
        return render_template('errors/config_error.html', error=error, error_type="Configuration File Not Found"), 500

    @app.errorhandler(InvalidConfigError)
    def invalid_config_error(error):
        """Handle invalid configuration errors."""
        logger.error(f"Invalid configuration: {error.message}")
        if hasattr(error, 'details') and error.details and 'validation_errors' in error.details:
            logger.error(f"Validation errors: {error.details['validation_errors']}")
        _telemetry_capture(error)
        return render_template('errors/config_error.html', error=error, error_type="Invalid Configuration"), 500

    @app.errorhandler(ConfigError)
    def config_error(error):
        """Handle general configuration errors."""
        logger.error(f"Configuration error: {error.message}")
        _telemetry_capture(error)
        return render_template('errors/config_error.html', error=error, error_type="Configuration Error"), 500

    @app.errorhandler(DetectionError)
    def detection_error(error):
        """Handle object detection errors."""
        logger.error(f"Detection error: {error.message}")
        logger.log_exception()
        return render_template('errors/500.html', error=error, error_message="Object detection error occurred"), 500

    @app.errorhandler(VideoStreamError)
    def video_stream_error(error):
        """Handle video stream errors."""
        logger.error(f"Video stream error: {error.message}")
        logger.log_exception()
        return render_template('errors/500.html', error=error, error_message="Video stream error occurred"), 500

    @app.errorhandler(BaseError)
    def base_error(error):
        """Handle base application errors."""
        logger.error(f"Application error: {error.message}")
        logger.log_exception()
        if _is_api_request():
            return jsonify({'success': False, 'error': {'code': 'application_error', 'message': error.message}}), 500
        return render_template('errors/500.html', error=error, error_message=error.message), 500

    @app.errorhandler(Exception)
    def handle_exception(error):
        """Handle all unhandled exceptions."""
        if isinstance(error, HTTPException):
            return error
        logger.error(f"Unhandled exception: {type(error).__name__}: {str(error)}")
        logger.log_exception()

        if _is_api_request():
            return jsonify(
                {'success': False, 'error': {'code': 'internal_server_error', 'message': str(error)}}
            ), 500

        # In debug mode, show more details
        if context['config'].get('general.debug', False):
            import traceback
            return render_template(
                'errors/500.html',
                error=error,
                error_message=str(error),
                traceback=traceback.format_exc()
            ), 500

        return render_template(
            'errors/500.html',
            error=error,
            error_message="An unexpected error occurred"
        ), 500


def register_signal_handlers(context: dict):
    """
    Register signal handlers for shutdown.

    Args:
        context (dict): Application context dictionary

    Returns:
        None
    """

    thread_manager = context['thread_manager']
    object_counters = context['object_counters']
    lock = context['lock']
    db_manager = context['db_manager']
    extension_manager = context.get('extension_manager')

    def shutdown_handler(signum=None, frame=None):
        """
        Shutdown handler for the application.

        Args:
            signum (int): Signal number.
            frame (frame): Current stack frame.
        """
        from system.utils.logger import Logger
        logger = Logger()

        logger.info("Received shutdown signal. Starting shutdown...")

        extension_event_bridge = context.get('extension_event_bridge')
        if extension_event_bridge:
            try:
                extension_event_bridge.stop(timeout=1.0)
            except Exception as e:
                logger.error(f"Error stopping extension event bridge: {e}")

        # Stop all threads and object counters
        try:
            with lock:
                counters_copy = object_counters.copy()

            if counters_copy:
                logger.info(f"Stopping {len(counters_copy)} object counter(s)...")
                results = thread_manager.stop_all_threads(counters_copy)

                # Cleanup any remaining counters
                for location, counter in counters_copy.items():
                    if location not in results or not results[location]:
                        try:
                            logger.info(f"Force cleanup for location: {location}")
                            counter.cleanup()
                        except Exception as e:
                            logger.error(f"Error during force cleanup for {location}: {e}")

                with lock:
                    object_counters.clear()
        except Exception as e:
            logger.error(f"Error during thread shutdown: {e}")

        # Stop extension workers before closing shared application resources.
        try:
            if extension_manager:
                logger.info("Stopping extensions...")
                extension_results = extension_manager.shutdown(timeout=5.0)
                for extension_id, stopped in extension_results.items():
                    if not stopped:
                        logger.warning(f"Extension '{extension_id}' did not stop cleanly")
        except Exception as e:
            logger.error(f"Error during extension shutdown: {e}")

        # Close database connections
        try:
            if db_manager:
                logger.info("Closing database connections...")
                db_manager.close()
        except Exception as e:
            logger.error(f"Error closing database: {e}")

        try:
            from system.utils.telemetry import get_telemetry
            telemetry = get_telemetry()
            telemetry.track('app_stopped')
            telemetry.shutdown(timeout=2.0)
        except Exception as e:
            logger.error(f"Error during telemetry shutdown: {e}")

        logger.info("Shutdown completed.")
        sys.exit(0)

    # Register signal handlers
    try:
        signal.signal(signal.SIGTERM, shutdown_handler)
    except (ValueError, OSError):
        # SIGTERM is not available on Windows
        pass

    try:
        signal.signal(signal.SIGINT, shutdown_handler)
    except (ValueError, OSError):
        # This should not happen, but need try handle it this shit
        pass

    # A thread that dies on its own leaves no trace: its exception never reaches a logger
    threading.excepthook = _report_thread_failure


def _report_thread_failure(args: Any) -> None:
    """
    Send a thread death to telemetry, keeping the traceback the interpreter would have printed.

    Args:
        args: The ThreadExcInfo object handed to threading.excepthook.

    Returns:
        None
    """
    try:
        from system.utils.telemetry import get_telemetry
        get_telemetry().capture_thread_exception(args)
    except Exception:
        pass

    try:
        # Replacing the hook silences stderr unless the original hook is still run
        threading.__excepthook__(args)
    except Exception:
        pass
