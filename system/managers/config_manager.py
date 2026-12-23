# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import ast
import copy
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Any, Dict, Optional, Union

from system.detection.registry import get_supported_architectures
from system.extensions.runtime.schema import frame_field_type
from system.utils.config_validator import validate_config
from system.utils.exception_handler import ConfigError, ConfigNotFoundError, InvalidConfigError
from system.utils.paths import project_root_from_config_path, resolve_project_path, set_project_root, \
    ensure_storage_layout
from system.utils.logger import Logger

""" Global variable to store the configuration data. """
config = None


class ConfigManager:
    _instance: Optional['ConfigManager'] = None
    _init_path: Optional[str] = None
    _config = None
    _lock: threading.RLock = threading.RLock()
    _ALLOWED_SECTIONS = frozenset({
        'general', 'server', 'datasets', 'users', 'db',
        'telemetry', 'form', 'detection_default', 'detections', 'api',
        'recording', 'notifications', 'extensions',
    })
    _STRING_ONLY_KEYS = frozenset({
        'users', 'password', 'role', 'label', 'video_path', 'weights_path',
        'secret_key', 'hmac_secret', 'uri', 'host', 'default_language',
    })

    def __new__(cls, config_path: Union[str, Path]) -> 'ConfigManager':
        """
        Create a new ConfigManager instance.

        Args:
            config_path: The path to the configuration file.

        Returns:
            ConfigManager: The ConfigManager instance.
        """
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(ConfigManager, cls).__new__(cls)
                if not os.path.isabs(config_path):
                    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                    config_path = os.path.join(project_root, config_path)
                cls._instance._config_path = str(config_path)
                cls._instance.project_root = project_root_from_config_path(str(config_path))
                set_project_root(cls._instance.project_root)
                cls._instance._config = cls._instance.read_config()
                cls._init_path = str(config_path)
            elif str(config_path) != cls._init_path:
                raise ValueError("Cannot instantiate ConfigManager with a different config path")
            return cls._instance

    @staticmethod
    def _atomic_write_json(path: str, data: Dict[str, Any]) -> None:
        """
        Write JSON data to a file atomically.

        Args:
            path: The path to the file.
            data: The data to write.

        Returns:
            None
        """
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix='.cfg_', suffix='.tmp', dir=str(target.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, target)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def read_config(self) -> Dict[str, Any]:
        """
        Read and parse the configuration file.

        Returns:
            Dict containing the configuration data.

        Raises:
            ConfigNotFoundError: If the configuration file doesn't exist.
            InvalidConfigError: If the configuration file contains invalid JSON or validation fails.
        """
        try:
            with open(self._config_path, 'r', encoding='utf-8') as config_file:
                config_data = json.load(config_file)
                if not isinstance(config_data, dict):
                    raise InvalidConfigError("Configuration must be a JSON object")

                # --- LEGACY CONFIG COMPATIBILITY LAYER ---
                # Transitional migration: upgrades legacy items (e.g. counting_area -> counting_areas).
                # Easily removable in a future major version by deleting config_migrator.py
                # and this 2-line block.
                from system.managers.config_migrator import migrate_legacy_config, migrate_onboarding
                config_data, migrated = migrate_legacy_config(config_data)
                config_data, onboarding_migrated = migrate_onboarding(config_data)
                migrated = migrated or onboarding_migrated
                # -----------------------------------------

                from system.utils.camera_schema import align_full_config
                aligned_data, changed = align_full_config(config_data)
                if changed or migrated:
                    config_data = aligned_data
                    try:
                        self._atomic_write_json(self._config_path, config_data)
                    except Exception:
                        pass
                else:
                    config_data = aligned_data

                # Validate configuration
                validate_config(config_data, self._config_path, raise_on_error=True,
                                supported_model_types=get_supported_architectures)

                return config_data
        except FileNotFoundError:
            raise ConfigNotFoundError(f"Configuration file '{self._config_path}' does not exist")
        except json.JSONDecodeError as e:
            raise InvalidConfigError(f"Invalid JSON in configuration file: {str(e)}")

    def get(self, keys: str, default: Optional[Any] = None) -> Any:
        """
        Returns a value from the config

        Args:
            keys: The keys to get the value from.
            default: The default value to return if the key is not found.

        Returns:
            Any: The value from the config.
        """
        with self._lock:
            keys_list = keys.split('.')
            val = self._config
            try:
                for key in keys_list:
                    val = val[key]
                return val
            except (KeyError, TypeError):
                return default

    def set(self, keys: str, value: Any) -> None:
        """
        Sets a value in the config
        
        Args:
            keys: The keys to set the value for.
            value: The value to set.

        Returns:
            None
        """
        with self._lock:
            keys_list = keys.split('.')
            val = self._config
            for key in keys_list[:-1]:
                val = val.setdefault(key, {})
            val[keys_list[-1]] = value

    def delete(self, keys: str) -> None:
        """
        Deletes a value from the config.
        
        Args:
            keys: The keys to delete the value from.

        Returns:
            None

        Raises:
            KeyError: If the key is not found in the configuration.
        """
        with self._lock:
            keys_list = keys.split('.')
            val = self._config
            try:
                for key in keys_list[:-1]:
                    val = val[key]
                del val[keys_list[-1]]
            except (KeyError, TypeError):
                raise KeyError(f"Key '{keys}' not found in configuration")

    def save_config(self) -> None:
        """
        Save the current configuration to file atomically.

        Returns:
            None

        Raises:
            ConfigError: If the configuration cannot be saved.
        """
        with self._lock:
            try:
                self._atomic_write_json(self._config_path, self._config)
            except Exception as e:
                logging.error(f"Error saving configuration: {str(e)}")
                raise ConfigError(f"Failed to save configuration: {str(e)}")

    @staticmethod
    def _get_extension_manager() -> Any | None:
        """Return the active ExtensionManager when running inside a Flask app context."""
        try:
            from system.utils.app_context import get_app_context
            app_context = get_app_context()
            return app_context.get('extension_manager') if app_context else None
        except (RuntimeError, KeyError, TypeError):
            return None

    @staticmethod
    def _split_form_key(key: str, current_config: Dict[str, Any]) -> list[str]:
        """
        Split a flattened form key into configuration path segments,
        preserving identifiers containing hyphens (e.g. detection location IDs, usernames).

        Args:
            key: The key to split.
            current_config: The current configuration.

        Returns:
            list[str]: The split key.
        """
        detections = current_config.get('detections')
        if key.startswith('extensions-'):
            parts = key.split('-')
            known_extension_ids = set(current_config.get('extensions', {}).keys())
            extension_manager = ConfigManager._get_extension_manager()
            if extension_manager:
                known_extension_ids.update(
                    item['id'] for item in extension_manager.list_extensions()
                )
            if len(parts) >= 3 and parts[1] in known_extension_ids:
                return ['extensions', parts[1]] + parts[2:]
        if key.startswith('detection_default-extensions-'):
            return ['detection_default', 'extensions'] + key[len('detection_default-extensions-'):].split('-')
        if isinstance(detections, dict) and key.startswith('detections-'):
            rest = key[len('detections-'):]
            for loc in sorted(detections.keys(), key=len, reverse=True):
                if rest == loc:
                    return ['detections', loc]
                if rest.startswith(f"{loc}-"):
                    sub_key = rest[len(f"{loc}-"):]
                    return ['detections', loc] + sub_key.split('-')

        users = current_config.get('users')
        if isinstance(users, dict) and key.startswith('users-'):
            rest = key[len('users-'):]
            for suffix in ('-password', '-role'):
                if rest.endswith(suffix):
                    username = rest[:-len(suffix)]
                    return ['users', username, suffix[1:]]
            return ['users', rest]

        return key.split('-')

    @staticmethod
    def _coerce_extension_field_value(
            extension_field_type: Optional[str],
            value: Any,
            existing_value: Any = None,
    ) -> tuple[Any, bool]:
        """
        Coerce a submitted extension setting form value to its declared type.

        Args:
            extension_field_type: Declared extension field type, or None.
            value: Submitted form value.
            existing_value: Value currently stored in configuration.

        Returns:
            tuple: (value to store, True when the existing value must be kept).
        """
        if extension_field_type == 'secret' and isinstance(value, str) and value == '':
            # Blank secret input means "keep the stored value" so editing
            # unrelated settings never wipes configured credentials.
            if existing_value is not None:
                return existing_value, True
        elif extension_field_type == 'json' and isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None, False
            try:
                parsed_json = json.loads(stripped)
            except (TypeError, ValueError) as exc:
                raise InvalidConfigError(
                    f"Invalid JSON value for extension setting: {exc}",
                    errors={'validation_errors': [f"Invalid JSON syntax: {exc}"]},
                ) from exc
            if not isinstance(parsed_json, (dict, list)):
                raise InvalidConfigError(
                    "JSON extension setting must be a JSON object or array",
                    errors={'validation_errors': ["JSON extension setting must be a JSON object or array"]},
                )
            return parsed_json, False
        elif extension_field_type == 'list' and isinstance(value, str):
            try:
                parsed_list = json.loads(value)
            except (TypeError, ValueError):
                parsed_list = None
            if isinstance(parsed_list, list):
                return [str(item).strip() for item in parsed_list if str(item).strip()], False
            return [
                line.strip()
                for line in value.replace('\r\n', '\n').split('\n')
                if line.strip()
            ], False
        return value, False

    def save_from_request(self, form_data: Dict[str, Any]) -> None:
        """
        Saves the config from the request

        Args:
            form_data (dict): The form data.

        Returns:
            None

        Raises:
            InvalidConfigError: If the merged configuration fails validation.
            ConfigError: If the configuration cannot be saved.
        """
        with self._lock:
            previous_config = copy.deepcopy(self._config)
            try:
                current_config = self.read_config()

                # Pre-process structured class form entries
                # e.g. detections-<loc>-classes-<id>-name and detections-<loc>-classes-<id>-enabled
                structured_classes = {}
                for key in list(form_data.keys()):
                    if '-classes-' in key:
                        parts = self._split_form_key(key, current_config)
                        if len(parts) >= 3 and parts[-3] == 'classes' and parts[-1] in ('name', 'enabled'):
                            prefix_path = tuple(parts[:-3])
                            cls_id = str(parts[-2])
                            if prefix_path not in structured_classes:
                                structured_classes[prefix_path] = {}
                            if cls_id not in structured_classes[prefix_path]:
                                structured_classes[prefix_path][cls_id] = {'name': '', 'enabled': False}
                            if parts[-1] == 'name':
                                structured_classes[prefix_path][cls_id]['name'] = str(form_data[key])
                            elif parts[-1] == 'enabled':
                                val = form_data[key]
                                is_on = (
                                    val in (
                                        True, 'true', 'on', '1', 1
                                    ) if not isinstance(val, str) else val.lower() in ('true', 'on', '1')
                                )
                                structured_classes[prefix_path][cls_id]['enabled'] = is_on

                for key, value in form_data.items():
                    clear_secret = False
                    if key.endswith('__clear'):
                        raw_clear = str(value).lower() in ('true', 'on', '1') if isinstance(value, str) else bool(value)
                        if not raw_clear:
                            continue
                        key = key[:-len('__clear')]
                        clear_secret = True
                    keys = self._split_form_key(key, current_config)
                    if not keys or keys[0] not in self._ALLOWED_SECTIONS:
                        continue
                    if keys and keys[0] == 'detections' and keys[-1] in (
                            'counting_area', 'counting_area_color', 'counting_areas', 'counting_area_direction'
                    ):
                        continue

                    if keys and len(keys) >= 3 and keys[-3] == 'classes' and keys[-1] in ('name', 'enabled'):
                        continue

                    current_level = current_config
                    for part in keys[:-1]:
                        current_level = current_level.setdefault(part, {})

                    extension_field_type = None
                    extension_manager = self._get_extension_manager()
                    if extension_manager and len(keys) >= 4:
                        if keys[0] == 'extensions' and keys[2] == 'settings':
                            extension_field_type = extension_manager.settings_registry.field_type(
                                keys[1], keys[3], 'extension'
                            )
                        elif keys[0] == 'extensions' and keys[2] == 'frames':
                            extension_field_type = frame_field_type(keys[3])
                        elif keys[0] == 'detections' and len(keys) >= 5 and keys[2] == 'extensions':
                            extension_field_type = extension_manager.settings_registry.field_type(
                                keys[3], keys[4], 'camera'
                            )
                        elif keys[0] == 'detection_default' and len(keys) >= 4 and keys[1] == 'extensions':
                            extension_field_type = extension_manager.settings_registry.field_type(
                                keys[2], keys[3], 'camera_default'
                            )

                    if clear_secret and extension_field_type == 'secret':
                        current_level[keys[-1]] = ''
                        continue

                    existing_value = current_level.get(keys[-1]) if isinstance(current_level, dict) else None
                    value, keep_existing = self._coerce_extension_field_value(
                        extension_field_type, value, existing_value
                    )
                    if keep_existing:
                        continue

                    is_string_field = (
                            keys[0] in self._STRING_ONLY_KEYS
                            or keys[-1] in self._STRING_ONLY_KEYS
                            or extension_field_type in ('text', 'textarea', 'select', 'camera', 'secret', 'json')
                    )
                    if isinstance(value, str) and not is_string_field:
                        try:
                            parsed_value = ast.literal_eval(value)
                            if isinstance(parsed_value, (list, dict, int, float, bool)):
                                value = parsed_value
                        except (ValueError, SyntaxError):
                            pass
                        if isinstance(value, str) and value.lower() in ['true', 'false', 'on', 'off']:
                            value = value.lower() in ['true', 'on']

                    if keys and keys[-1] == 'socketio_transports':
                        if isinstance(value, str):
                            if ',' in value:
                                value = [x.strip().strip("'\"") for x in value.split(',') if x.strip()]
                            elif value.strip():
                                value = [value.strip().strip("'\"")]
                        if isinstance(value, (list, tuple)):
                            value = [str(x) for x in value if str(x).strip()]
                        elif isinstance(value, str) and value:
                            value = [value]
                        elif not value:
                            value = ['polling', 'websocket']

                    if keys and (
                            keys[-1] in ('indicator_detected_color', 'indicator_counted_color') or keys[-1].endswith(
                        '_color')):
                        try:
                            from system.utils.validators import normalize_color_value
                            value = normalize_color_value(value, label=keys[-1])
                        except Exception:
                            pass

                    if keys and keys[-1] == 'options' and 'custom_fields' in keys:
                        if isinstance(value, str):
                            try:
                                parsed_opts = json.loads(value)
                                if isinstance(parsed_opts, list):
                                    value = [str(x).strip() for x in parsed_opts if str(x).strip()]
                                else:
                                    raise ValueError()
                            except Exception:
                                lines = [x.strip() for x in value.replace('\r\n', '\n').split('\n') if x.strip()]
                                if len(lines) == 1 and ',' in lines[0]:
                                    lines = [x.strip() for x in lines[0].split(',') if x.strip()]
                                value = lines
                        elif isinstance(value, (list, tuple)):
                            value = [str(x).strip() for x in value if str(x).strip()]

                    current_level[keys[-1]] = value

                # Apply structured classes
                for prefix_path, classes_dict in structured_classes.items():
                    target = current_config
                    for part in prefix_path:
                        target = target.setdefault(part, {})
                    target['classes'] = classes_dict

                # Clean up non-select options and sync renamed field keys in custom_fields
                def _clean_and_sync_custom_fields(cf_dict):
                    if not isinstance(cf_dict, dict):
                        return
                    for fname, fcfg in list(cf_dict.items()):
                        if isinstance(fcfg, dict):
                            ftype = fcfg.get('type')
                            if ftype != 'select' and 'options' in fcfg:
                                fcfg.pop('options', None)
                            new_name = fcfg.get('name')
                            if new_name and new_name != fname and isinstance(new_name, str) and re.match(
                                    r'^[a-zA-Z0-9_]+$', new_name):
                                cf_dict[new_name] = cf_dict.pop(fname)

                if 'form' in current_config and isinstance(current_config['form'], dict):
                    _clean_and_sync_custom_fields(current_config['form'].get('custom_fields'))
                if 'detections' in current_config and isinstance(current_config['detections'], dict):
                    for cam in current_config['detections'].values():
                        if isinstance(cam, dict):
                            _clean_and_sync_custom_fields(cam.get('custom_fields'))

                from system.utils.camera_schema import align_full_config
                current_config, _ = align_full_config(current_config)

                validate_config(current_config, self._config_path, raise_on_error=True,
                                supported_model_types=get_supported_architectures)
                extension_manager = self._get_extension_manager()
                if extension_manager:
                    # Required settings belong to enabled extensions only. Disabled
                    # extensions may be configured later and must not block saving
                    # unrelated application settings.
                    extension_configs = current_config.get('extensions', {})
                    enabled_extension_ids = {
                        extension_id
                        for extension_id, extension_config in extension_configs.items()
                        if isinstance(extension_config, dict)
                           and extension_config.get('enabled') is True
                    } if isinstance(extension_configs, dict) else set()
                    extension_errors = extension_manager.validate_settings(
                        current_config, extension_ids=enabled_extension_ids
                    )
                    if extension_errors:
                        raise InvalidConfigError(
                            "Extension settings validation failed:\n" + "\n".join(extension_errors),
                            errors={'validation_errors': extension_errors},
                        )
                self._config = current_config
                try:
                    self.save_config()
                except Exception:
                    self._config = previous_config
                    raise
            except InvalidConfigError:
                self._config = previous_config
                raise
            except ConfigError:
                self._config = previous_config
                raise
            except Exception as e:
                self._config = previous_config
                logging.error(f"Error saving configuration: {str(e)}")
                raise ConfigError(f"Failed to save configuration: {str(e)}")

    def resolve_path(self, relative_path: Optional[str]) -> Optional[str]:
        """
        Resolve a project-relative path from config.json.
        
        Args:
            relative_path (Optional[str]): The relative path to resolve.

        Returns:
            Optional[str]: The resolved path
        """
        return resolve_project_path(relative_path, self.project_root)

    def reload_config(self, validate: bool = True) -> None:
        """
        Reloads the configuration file from disk.

        Args:
            validate (bool): Whether to validate the configuration after reloading. Defaults to True.

        Returns:
            None
        """
        try:
            # Temporarily disable validation if requested
            if not validate:
                # Read without validation
                with open(self._config_path, 'r', encoding='utf-8') as config_file:
                    config_data = json.load(config_file)
                    if not isinstance(config_data, dict):
                        raise InvalidConfigError("Configuration must be a JSON object")
                    from system.managers.config_migrator import migrate_legacy_config
                    config_data, _ = migrate_legacy_config(config_data)
                    self._config = config_data
            else:
                self._config = self.read_config()
        except ConfigError as e:
            logging.error(f"Error reloading configuration: {str(e)}")
            raise


# ------------------------------------------------------------------
# Initialize config
# ------------------------------------------------------------------

def init_config(config_path: str = "config/config.json") -> ConfigManager:
    """
    Initializes the global configuration instance.

    Args:
        config_path (str): Path to the configuration file

    Returns:
        ConfigManager: Configuration instance
    """
    global config
    if config is None:
        config = ConfigManager(config_path)
        ensure_storage_layout(config.project_root)
        Logger.configure_from_config(config)
    return config
