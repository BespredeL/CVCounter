# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import os
import re
from collections.abc import Callable
from typing import Any, Dict, List, Optional

from system.utils.exception_handler import InvalidConfigError
from system.utils.inference_devices import normalize_device
from system.utils.paths import project_root_from_config_path
from system.utils.preview_settings import (
    normalize_preview_fps,
    normalize_preview_quality,
    normalize_preview_scale,
)


class ConfigValidator:
    """Validator for application configuration."""

    def __init__(self, supported_model_types: Callable[[], list[str]]):
        """
        Args:
            supported_model_types (Callable[[], list[str]]): Returns the model_type
                names the runtime accepts, so this module stays free of the detection
                backends it validates against

        Returns:
            None
        """
        self.supported_model_types = supported_model_types
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def validate(self, config: Dict[str, Any], config_path: Optional[str] = None) -> tuple[bool, List[str], List[str]]:
        """
        Validate the entire configuration.

        Args:
            config (dict): Configuration dictionary to validate
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            tuple: (is_valid, errors, warnings)
        """
        self.errors = []
        self.warnings = []

        # Validate top-level sections
        self._validate_general(config.get('general', {}))
        self._validate_server(config.get('server', {}))
        self._validate_users(config.get('users', {}))
        self._validate_db(config.get('db', {}), config_path)
        self._validate_telemetry(config.get('telemetry', {}))
        self._validate_form(config.get('form', {}))
        self._validate_api(config.get('api', {}))
        self._validate_detection_default(config.get('detection_default', {}), config_path)
        self._validate_detections(config.get('detections', {}), config_path)
        extensions = config.get('extensions', {})
        if not isinstance(extensions, dict):
            self.errors.append("'extensions' must be an object")

        is_valid = len(self.errors) == 0
        return is_valid, self.errors, self.warnings

    @staticmethod
    def _project_path(relative_path: str, config_path: Optional[str]) -> str:
        """
        Project path resolver.

        Args:
            relative_path (str): Relative path
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            str: Resolved path
        """
        if os.path.isabs(relative_path):
            return relative_path
        if config_path:
            return os.path.normpath(os.path.join(project_root_from_config_path(config_path), relative_path))
        return relative_path

    def _validate_general(self, general: Dict[str, Any]) -> None:
        """
        Validate general configuration section.

        Args:
            general (dict): General configuration section

        Returns:
            None
        """

        if not general:
            self.errors.append("Section 'general' is required")
            return

        # Validate debug
        if 'debug' not in general:
            self.warnings.append("'general.debug' not set, defaulting to False")
        elif not isinstance(general['debug'], bool):
            self.errors.append("'general.debug' must be a boolean")

        # Validate log_path
        if 'log_path' in general:
            log_path = general['log_path']
            if not isinstance(log_path, str):
                self.errors.append("'general.log_path' must be a string")
            elif log_path:
                # Check if directory exists or can be created
                log_dir = os.path.dirname(log_path) or '.'
                if not os.path.exists(log_dir) and not os.access(os.path.dirname(log_dir) or '.', os.W_OK):
                    self.warnings.append(f"Log directory '{log_dir}' does not exist and may not be writable")

        # Validate log_level
        if 'log_level' in general:
            valid_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
            if general['log_level'] not in valid_levels:
                self.errors.append(f"'general.log_level' must be one of: {', '.join(valid_levels)}")

        # Validate default_language
        if 'default_language' in general:
            if not isinstance(general['default_language'], str):
                self.errors.append("'general.default_language' must be a string")
            elif general['default_language'] not in ['ru', 'en']:
                self.warnings.append(f"Unknown language '{general['default_language']}', expected 'ru' or 'en'")

    def _validate_server(self, server: Dict[str, Any]) -> None:
        """
        Validate server configuration section.

        Args:
            server (dict): Server configuration section

        Returns:
            None
        """

        if not server:
            self.errors.append("Section 'server' is required")
            return

        # Validate host
        if 'host' not in server:
            self.warnings.append("'server.host' not set, defaulting to '0.0.0.0'")
        elif not isinstance(server['host'], str):
            self.errors.append("'server.host' must be a string")

        # Validate port
        if 'port' in server:
            port = server['port']
            if isinstance(port, bool) or not isinstance(port, int):
                self.errors.append("'server.port' must be an integer")
            elif not (1 <= port <= 65535):
                self.errors.append("'server.port' must be between 1 and 65535")

        # Validate allowed_origins
        if 'allowed_origins' in server:
            origins = server['allowed_origins']
            if isinstance(origins, str):
                # Single origin as string
                if not origins.startswith(('*', 'http://', 'https://')):
                    self.warnings.append(
                        f"'server.allowed_origins' should start with '*', 'http://' or 'https://': {origins}")
            elif isinstance(origins, list):
                # Multiple origins as list
                for origin in origins:
                    if not isinstance(origin, str):
                        self.errors.append("'server.allowed_origins' list items must be strings")
                    elif not origin.startswith(('*', 'http://', 'https://')):
                        self.warnings.append(f"Origin should start with '*', 'http://' or 'https://': {origin}")
            else:
                self.errors.append("'server.allowed_origins' must be a string or a list of strings")

        # Validate socketio_transports
        if 'socketio_transports' in server:
            transports = server['socketio_transports']
            if isinstance(transports, str):
                transports = [transports]
            if not isinstance(transports, list):
                self.errors.append("'server.socketio_transports' must be a list of strings")
            elif not transports:
                self.warnings.append("'server.socketio_transports' is empty; defaults to ['polling', 'websocket']")
            else:
                valid_transports = {'polling', 'websocket'}
                for t in transports:
                    if not isinstance(t, str):
                        self.errors.append("'server.socketio_transports' items must be strings")
                    elif t not in valid_transports:
                        self.warnings.append(f"Unknown Socket.IO transport '{t}', expected 'polling' or 'websocket'")

    def _validate_users(self, users: Dict[str, Any]) -> None:
        """
        Validate users configuration section.

        Args:
            users (dict): Users configuration section

        Returns:
            None
        """

        if not users:
            self.warnings.append("No users defined in configuration. Authentication will not work.")

        for username, entry in users.items():
            if not isinstance(username, str) or not username:
                self.errors.append(f"Invalid username in users section: {username}")
            if isinstance(entry, dict):
                password_hash = entry.get('password')
                role = entry.get('role', 'admin')
                if not isinstance(role, str) or role not in ('admin', 'user'):
                    self.errors.append(f"Invalid role for user '{username}': must be 'admin' or 'user'")
            else:
                password_hash = entry
            if not isinstance(password_hash, str) or not password_hash:
                self.errors.append(f"Invalid password hash for user '{username}'")
            elif not password_hash.startswith(('pbkdf2:', 'scrypt:', 'argon2:')):
                self.warnings.append(f"Password hash for user '{username}' may not be in a recognized format")

    def _validate_telemetry(self, telemetry: Dict[str, Any]) -> None:
        """
        Validate optional telemetry configuration section.

        Args:
            telemetry (dict): Telemetry configuration section

        Returns:
            None
        """
        if not telemetry:
            return

        if 'enabled' in telemetry and not isinstance(telemetry['enabled'], bool):
            self.errors.append("'telemetry.enabled' must be a boolean")

        if 'endpoint' in telemetry:
            endpoint = telemetry['endpoint']
            if not isinstance(endpoint, str):
                self.errors.append("'telemetry.endpoint' must be a string")
            elif endpoint and not endpoint.startswith(('http://', 'https://')):
                self.errors.append("'telemetry.endpoint' must start with http:// or https://")

        for bool_key in ('send_errors', 'send_usage', 'compress'):
            if bool_key in telemetry and not isinstance(telemetry[bool_key], bool):
                self.errors.append(f"'telemetry.{bool_key}' must be a boolean")

        for int_key, upper_limit in {
                'flush_interval_sec': 86400,
                'max_batch_size': 500,
                'max_queue_size': 5000,
                'max_stack_chars': 100000,
                'error_dedup_sec': 86400,
                'timeout_sec': 60,
        }.items():
            if int_key not in telemetry:
                continue
            value = telemetry[int_key]
            if not isinstance(value, int) or isinstance(value, bool):
                self.errors.append(f"'telemetry.{int_key}' must be an integer")
            elif value < 1:
                self.errors.append(f"'telemetry.{int_key}' must be >= 1")
            elif value > upper_limit:
                self.errors.append(f"'telemetry.{int_key}' must be <= {upper_limit}")

        if 'hmac_secret' in telemetry and not isinstance(telemetry['hmac_secret'], str):
            self.errors.append("'telemetry.hmac_secret' must be a string")

    def _validate_api(self, api: Dict[str, Any]) -> None:
        """
        Validate API configuration section.

        Args:
            api (dict): API configuration section

        Returns:
            None
        """
        if not api:
            return

        if 'enabled' in api and not isinstance(api['enabled'], bool):
            self.errors.append("'api.enabled' must be a boolean")

        if 'keys' in api:
            if not isinstance(api['keys'], list):
                self.errors.append("'api.keys' must be a list")
            else:
                for idx, entry in enumerate(api['keys']):
                    if not isinstance(entry, dict):
                        self.errors.append(f"'api.keys[{idx}]' must be an object")
                        continue
                    if 'key' not in entry or not isinstance(entry['key'], str) or not entry['key'].strip():
                        self.errors.append(f"'api.keys[{idx}].key' is required and must be a non-empty string")
                    if 'role' in entry and entry['role'] not in ('read', 'write', 'admin'):
                        self.errors.append(f"'api.keys[{idx}].role' must be one of: read, write, admin")
                    if 'enabled' in entry and not isinstance(entry['enabled'], bool):
                        self.errors.append(f"'api.keys[{idx}].enabled' must be a boolean")

    def _validate_db(self, db: Dict[str, Any], config_path: Optional[str] = None) -> None:
        """
        Validate database configuration section.

        Args:
            db (dict): Database configuration section
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            None
        """

        if not db:
            self.errors.append("Section 'db' is required")
            return

        # Validate uri
        if 'uri' not in db:
            self.warnings.append("'db.uri' not set, will use in-memory database")
        elif not isinstance(db['uri'], str):
            self.errors.append("'db.uri' must be a string")
        elif db['uri'].startswith('sqlite:///'):
            # Extract path for SQLite
            db_path = db['uri'].replace('sqlite:///', '')
            if db_path and db_path != ':memory:':
                # Resolve relative paths
                if config_path and not os.path.isabs(db_path):
                    db_path = self._project_path(db_path, config_path)
                db_dir = os.path.dirname(db_path) or '.'
                if db_dir and not os.path.exists(db_dir):
                    parent_dir = os.path.dirname(os.path.abspath(db_dir))
                    if parent_dir and not os.path.exists(parent_dir):
                        self.warnings.append(f"Database parent directory '{parent_dir}' does not exist yet")

        # Validate prefix
        if 'prefix' in db and not isinstance(db['prefix'], str):
            self.errors.append("'db.prefix' must be a string")

    def _validate_form(self, form: Dict[str, Any]) -> None:
        """
        Validate form configuration section.

        Args:
            form (dict): Form configuration section

        Returns:
            None
        """

        if 'custom_fields' in form:
            self._validate_custom_fields(form['custom_fields'], 'form.custom_fields')

    def _validate_custom_fields(self, custom_fields: Any, prefix: str) -> None:
        """
        Validate custom_fields dictionary structure.

        Args:
            custom_fields: Custom fields dictionary
            prefix: Prefix for error messages

        Returns:
            None
        """
        if custom_fields is None:
            return
        if not isinstance(custom_fields, dict):
            self.errors.append(f"'{prefix}' must be a dictionary")
            return

        for field_name, field_config in custom_fields.items():
            if not isinstance(field_config, dict):
                self.errors.append(f"'{prefix}.{field_name}' must be a dictionary")
                continue

            # Validate required fields
            if 'name' not in field_config:
                self.errors.append(f"'{prefix}.{field_name}' missing 'name' field")
            if 'label' not in field_config:
                self.errors.append(f"'{prefix}.{field_name}' missing 'label' field")
            if 'type' not in field_config:
                self.errors.append(f"'{prefix}.{field_name}' missing 'type' field")

            # Validate type
            if 'type' in field_config:
                valid_types = ['text', 'textarea', 'date', 'datetime-local', 'select', 'number']
                if field_config['type'] not in valid_types:
                    self.warnings.append(f"Unknown field type '{field_config['type']}' in '{prefix}.{field_name}'")

            # Validate options for select type
            if field_config.get('type') == 'select':
                if 'options' not in field_config:
                    self.errors.append(f"'{prefix}.{field_name}' of type 'select' missing 'options'")
                elif not isinstance(field_config['options'], list):
                    self.errors.append(f"'{prefix}.{field_name}.options' must be a list")

    def _validate_detection_default(self, detection_default: Dict[str, Any], config_path: Optional[str] = None) -> None:
        """
        Validate detection_default configuration section.

        Args:
            detection_default (dict): Detection default configuration section
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            None
        """

        if not detection_default:
            self.warnings.append("Section 'detection_default' not found, some detections may fail")
            return

        self._validate_detection_config(detection_default, 'detection_default', config_path)

    def _validate_detections(self, detections: Dict[str, Any], config_path: Optional[str] = None) -> None:
        """
        Validate detections configuration section.

        Args:
            detections (dict): Detections configuration section
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            None
        """

        if not detections:
            self.warnings.append("No detections configured")

        for location, detection_config in detections.items():
            if not isinstance(location, str) or not location:
                self.errors.append(f"Invalid detection location name: {location}")
                continue

            if not isinstance(detection_config, dict):
                self.errors.append(f"Detection '{location}' must be a dictionary")
                continue

            # Validate label
            if 'label' not in detection_config:
                self.warnings.append(f"Detection '{location}' missing 'label', using location name")

            # Validate detection-specific config
            self._validate_detection_config(detection_config, f"detections.{location}", config_path)

    def _validate_unit_interval(self, config: Dict[str, Any], prefix: str, key: str) -> None:
        """
        Require a tracker score or overlap threshold in the range 0..1.

        Args:
            config (dict): Configuration section
            prefix (str): Prefix for error messages
            key (str): Key to validate
        
        Returns:
            None
        """
        if key not in config:
            return
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self.errors.append(f"'{prefix}.{key}' must be a number")
        elif not (0.0 <= float(value) <= 1.0):
            self.errors.append(f"'{prefix}.{key}' must be between 0.0 and 1.0")

    def _validate_positive_int(self, config: Dict[str, Any], prefix: str, key: str) -> None:
        """
        Require a tracker frame count of at least 1.

        Args:
            config (dict): Configuration section
            prefix (str): Prefix for error messages
            key (str): Key to validate
        
        Returns:
            None
        """
        if key not in config:
            return
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            self.errors.append(f"'{prefix}.{key}' must be an integer of at least 1")

    def _validate_preview(self, config: Dict[str, Any], prefix: str, key: str,
                          normalize: Callable[[Any], int]) -> None:
        """
        Require a browser preview parameter inside the range the counter reads it in.

        Args:
            config (dict): Configuration section
            prefix (str): Prefix for error messages
            key (str): Key to validate
            normalize (Callable[[Any], int]): Normalize function
        
        Returns:
            None
        """
        if key not in config:
            return
        try:
            normalize(config[key])
        except ValueError as exc:
            self.errors.append(f"'{prefix}.{key}' {exc}")

    def _validate_detection_config(self, config: Dict[str, Any], prefix: str,
                                   config_path: Optional[str] = None) -> None:
        """
        Validate a single detection configuration.

        Args:
            config (dict): Detection configuration section
            prefix (str): Prefix for error messages
            config_path (str, optional): Path to config file for relative path validation

        Returns:
            None
        """

        # Validate model_type
        if 'model_type' in config:
            supported = self.supported_model_types()
            if config['model_type'] not in supported:
                self.warnings.append(
                    f"'{prefix}.model_type' is '{config['model_type']}', "
                    f"supported types: {', '.join(supported)}"
                )

        # Validate weights_path
        if 'weights_path' in config:
            weights_path = config['weights_path']
            if not isinstance(weights_path, str):
                self.errors.append(f"'{prefix}.weights_path' must be a string")
            elif not weights_path.strip():
                self.warnings.append(f"'{prefix}.weights_path' is empty")
            else:
                resolved_path = self._project_path(weights_path, config_path)
                if not os.path.exists(resolved_path):
                    self.warnings.append(
                        f"Model weights file not found for '{prefix}': '{resolved_path}'"
                    )

        # Validate confidence
        if 'confidence' in config:
            confidence = config['confidence']
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                self.errors.append(f"'{prefix}.confidence' must be a number")
            elif not (0.0 <= confidence <= 1.0):
                self.errors.append(f"'{prefix}.confidence' must be between 0.0 and 1.0")

        # Validate iou
        if 'iou' in config:
            iou = config['iou']
            if isinstance(iou, bool) or not isinstance(iou, (int, float)):
                self.errors.append(f"'{prefix}.iou' must be a number")
            elif not (0.0 <= iou <= 1.0):
                self.errors.append(f"'{prefix}.iou' must be between 0.0 and 1.0")

        self._validate_unit_interval(config, prefix, 'tracker_iou')
        self._validate_unit_interval(config, prefix, 'tracker_track_thresh')
        self._validate_unit_interval(config, prefix, 'tracker_low_thresh')
        self._validate_positive_int(config, prefix, 'tracker_max_age')
        self._validate_positive_int(config, prefix, 'tracker_min_hits')

        self._validate_preview(config, prefix, 'video_show_scale', normalize_preview_scale)
        self._validate_preview(config, prefix, 'video_show_quality', normalize_preview_quality)
        self._validate_preview(config, prefix, 'video_fps', normalize_preview_fps)

        # Validate device
        if 'device' in config:
            try:
                device = normalize_device(config['device'], config.get('model_type'))
            except ValueError as exc:
                self.errors.append(f"'{prefix}.device' {exc}")
            else:
                if isinstance(device, int) and device < 0:
                    self.warnings.append(f"'{prefix}.device' is {device}, negative values may cause issues")

        # Warn on legacy zone fields if still present in raw config
        if 'counting_area' in config or 'counting_area_color' in config or 'counting_area_direction' in config:
            self.warnings.append(
                f"'{prefix}' contains legacy counting area fields ('counting_area', 'counting_area_color', 'counting_area_direction'); "
                f"use 'counting_areas' instead"
            )

        # Validate indicator state colors
        for color_key in ('indicator_detected_color', 'indicator_counted_color'):
            if color_key in config:
                color = config[color_key]
                if isinstance(color, str):
                    if not re.match(r'^#[0-9a-fA-F]{6}$|^#[0-9a-fA-F]{3}$', color.strip()):
                        self.errors.append(f"'{prefix}.{color_key}' must be a valid hex color string or list of 3 integers (BGR)")
                elif not isinstance(color, list) or len(color) != 3:
                    self.errors.append(f"'{prefix}.{color_key}' must be a list of 3 integers (BGR) or hex string")
                elif not all(not isinstance(c, bool) and isinstance(c, int) and 0 <= c <= 255 for c in color):
                    self.errors.append(f"'{prefix}.{color_key}' values must be integers between 0 and 255")

        # Validate counting_areas (multi-zone)
        if 'counting_areas' in config:
            counting_areas = config['counting_areas']
            if not isinstance(counting_areas, list):
                self.errors.append(f"'{prefix}.counting_areas' must be a list")
            elif len(counting_areas) < 1:
                self.errors.append(f"'{prefix}.counting_areas' must contain at least one zone")
            else:
                for i, zone in enumerate(counting_areas):
                    zone_prefix = f"'{prefix}.counting_areas[{i}]'"
                    if isinstance(zone, dict):
                        points = zone.get('points')
                        if not isinstance(points, list) or len(points) < 3:
                            self.errors.append(f"{zone_prefix}.points must have at least 3 points")
                        else:
                            for j, point in enumerate(points):
                                if not isinstance(point, list) or len(point) != 2:
                                    self.errors.append(f"{zone_prefix}.points[{j}] must be a list of 2 numbers")
                                elif not all(not isinstance(coord, bool) and isinstance(coord, (int, float)) for coord in point):
                                    self.errors.append(f"{zone_prefix}.points[{j}] coordinates must be numbers")
                        if 'color' in zone:
                            color = zone['color']
                            if not isinstance(color, list) or len(color) != 3:
                                self.errors.append(f"{zone_prefix}.color must be a list of 3 integers (BGR)")
                            elif not all(not isinstance(c, bool) and isinstance(c, int) and 0 <= c <= 255 for c in color):
                                self.errors.append(
                                    f"{zone_prefix}.color values must be integers between 0 and 255"
                                )
                    elif isinstance(zone, list):
                        if len(zone) < 3:
                            self.errors.append(f"{zone_prefix} must have at least 3 points")
                        else:
                            for j, point in enumerate(zone):
                                if not isinstance(point, list) or len(point) != 2:
                                    self.errors.append(f"{zone_prefix}[{j}] must be a list of 2 numbers")
                    else:
                        self.errors.append(f"{zone_prefix} must be an object or a polygon point list")

        # Validate dataset_create
        if 'dataset_create' in config:
            dataset_create = config['dataset_create']
            if not isinstance(dataset_create, dict):
                self.errors.append(f"'{prefix}.dataset_create' must be a dictionary")
            else:
                if 'enable' in dataset_create and not isinstance(dataset_create['enable'], bool):
                    self.errors.append(f"'{prefix}.dataset_create.enable' must be a boolean")
                if 'probability' in dataset_create:
                    prob = dataset_create['probability']
                    if not isinstance(prob, (int, float)) or isinstance(prob, bool) or not (0.0 <= prob <= 1.0):
                        self.errors.append(f"'{prefix}.dataset_create.probability' must be a number between 0.0 and 1.0")
                if 'path' in dataset_create:
                    path = dataset_create['path']
                    if not isinstance(path, str):
                        self.errors.append(f"'{prefix}.dataset_create.path' must be a string")

        # Validate recording
        if 'recording' in config:
            recording = config['recording']
            if not isinstance(recording, dict):
                self.errors.append(f"'{prefix}.recording' must be a dictionary")
            else:
                if 'enable' in recording and not isinstance(recording['enable'], bool):
                    self.errors.append(f"'{prefix}.recording.enable' must be a boolean")
                if 'path' in recording:
                    path = recording['path']
                    if not isinstance(path, str):
                        self.errors.append(f"'{prefix}.recording.path' must be a string")
                if 'idle_timeout' in recording:
                    idle_timeout = recording['idle_timeout']
                    if not isinstance(idle_timeout, (int, float)) or isinstance(idle_timeout, bool):
                        self.errors.append(f"'{prefix}.recording.idle_timeout' must be a number")
                    elif idle_timeout < 0:
                        self.errors.append(f"'{prefix}.recording.idle_timeout' must be >= 0")

        # Validate custom_fields (detection-specific)
        if 'custom_fields' in config:
            self._validate_custom_fields(config['custom_fields'], f"{prefix}.custom_fields")


def validate_config(config: Dict[str, Any], config_path: Optional[str] = None, raise_on_error: bool = True, *,
                    supported_model_types: Callable[[], list[str]]) -> tuple[bool, List[str], List[str]]:
    """
    Validate configuration and optionally raise exception on errors.

    Args:
        config (dict): Configuration dictionary to validate
        config_path (str, optional): Path to config file for relative path validation
        raise_on_error (bool): If True, raise InvalidConfigError on validation errors
        supported_model_types (Callable[[], list[str]]): Returns the model_type names
            the runtime accepts, passed in so this module does not import the backends

    Returns:
        tuple: (is_valid, errors, warnings)

    Raises:
        InvalidConfigError: If validation fails and raise_on_error is True
    """

    validator = ConfigValidator(supported_model_types)
    is_valid, errors, warnings = validator.validate(config, config_path)

    # Try to log warnings, but don't fail if logger is not available
    if warnings:
        try:
            import sys
            for warning in warnings:
                print(f"Config validation warning: {warning}", file=sys.stderr)
        except Exception:
            pass

    if not is_valid and raise_on_error:
        error_message = "Configuration validation failed:\n" + "\n".join(f"  - {error}" for error in errors)
        raise InvalidConfigError(error_message, errors={'validation_errors': errors})

    return is_valid, errors, warnings
