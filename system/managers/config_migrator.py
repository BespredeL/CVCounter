# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""
Legacy Configuration Compatibility and Migration Layer.

-------------------------------------------------------------------------------
DEPRECATION NOTICE & FUTURE REMOVAL GUIDE:
This module provides a transitional compatibility layer to automatically upgrade
older CVCounter configuration formats to the modern canonical schema.

Legacy configuration items handled by this module:
1. `counting_area`: Single-polygon vertex list [[x, y], ...].
   Migrated into modern multi-zone `counting_areas`: [{'points': [...], 'color': [...], 'direction': '...'}]
2. `counting_area_color`: Global 3-channel BGR color list [B, G, R].
   Migrated into individual zone color `counting_areas[i].color`.
3. `counting_area_direction`: Direction string ('any', 'top_to_bottom', etc.).
   Migrated into individual zone direction `counting_areas[i].direction`.
4. `modules`: Legacy extension configuration blocks (`modules.<id>`, `detection_default.modules.<id>`,
   `detections.<camera>.modules.<id>`). Migrated into `extensions.<id>`, `detection_default.extensions.<id>`,
   and `detections.<camera>.extensions.<id>`.

When all installations are upgraded in future major releases, this compatibility
layer can be cleanly removed by:
  1. Deleting this file (`system/managers/config_migrator.py`).
  2. Removing the single call `migrate_legacy_config(config_data)` in
     `system/managers/config_manager.py`.
-------------------------------------------------------------------------------
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from system.utils.logger import Logger

_logger = Logger()

ONBOARDING_VERSION = 1

DEFAULT_COUNTING_AREA_COLOR: List[int] = [67, 211, 255]
LEGACY_DETECTION_KEYS: Tuple[str, ...] = (
    "counting_area",
    "counting_area_color",
    "counting_area_direction",
)


def is_legacy_detection_entry(det_cfg: Dict[str, Any], name: str = "") -> bool:
    """
    Check if a detection dictionary contains any legacy configuration fields.

    Args:
        det_cfg (dict): Detection configuration dictionary.
        name (str): Optional name of entry (e.g. 'detections.road_cam')

    Returns:
        bool: True if legacy fields are present.
    """
    if not isinstance(det_cfg, dict):
        return False
    if any(key in det_cfg for key in LEGACY_DETECTION_KEYS):
        return True
    if name.startswith("detections."):
        cam_id = name[len("detections."):]
        dataset_cfg = det_cfg.get("dataset_create")
        if isinstance(dataset_cfg, dict) and "path" in dataset_cfg:
            path_val = str(dataset_cfg["path"]).replace('\\', '/').rstrip('/')
            safe_id = re.sub(r'[^A-Za-z0-9-_]+', '', cam_id)
            for suffix in (f"/{cam_id}", f"/{safe_id}"):
                if suffix != "/" and path_val.endswith(suffix):
                    return True
    return False


def is_legacy_config(config_data: Dict[str, Any]) -> bool:
    """
    Check whether a complete application config dictionary contains legacy fields.

    Args:
        config_data (dict): Full configuration dictionary.

    Returns:
        bool: True if any legacy detection or camera setting is detected.
    """
    if not isinstance(config_data, dict):
        return False

    # Check detection_default
    det_default = config_data.get("detection_default")
    if isinstance(det_default, dict) and is_legacy_detection_entry(det_default, name="detection_default"):
        return True

    # Check detections.<camera>
    detections = config_data.get("detections")
    if isinstance(detections, dict):
        for cam_name, cam_cfg in detections.items():
            if isinstance(cam_cfg, dict) and is_legacy_detection_entry(cam_cfg, name=f"detections.{cam_name}"):
                return True

    return False


def get_legacy_fields_detected(config_data: Dict[str, Any]) -> List[str]:
    """
    Return a list of paths where legacy configuration fields were detected.

    Args:
        config_data (dict): Full configuration dictionary.

    Returns:
        list[str]: Descriptions of legacy fields found (e.g. "detections.road_cam.counting_area").
    """
    detected: List[str] = []
    if not isinstance(config_data, dict):
        return detected

    det_default = config_data.get("detection_default")
    if isinstance(det_default, dict):
        for key in LEGACY_DETECTION_KEYS:
            if key in det_default:
                detected.append(f"detection_default.{key}")

    detections = config_data.get("detections")
    if isinstance(detections, dict):
        for cam_name, cam_cfg in detections.items():
            if isinstance(cam_cfg, dict):
                for key in LEGACY_DETECTION_KEYS:
                    if key in cam_cfg:
                        detected.append(f"detections.{cam_name}.{key}")

    return detected


def migrate_detection_entry(det_cfg: Dict[str, Any], name: str = "") -> Tuple[Dict[str, Any], bool]:
    """
    Migrate a single detection section (camera config or detection_default).

    Converts legacy single-zone `counting_area`, `counting_area_color`, and
    `counting_area_direction` into modern `counting_areas`. Removes the obsolete
    keys so the stored configuration remains strictly canonical.

    Args:
        det_cfg (dict): Detection configuration dictionary.
        name (str): Identifier for logging (e.g. 'detections.road_cam').

    Returns:
        tuple[dict, bool]: (Updated dictionary, was_modified boolean).
    """
    if not isinstance(det_cfg, dict):
        return det_cfg, False

    migrated = False

    has_legacy_area = "counting_area" in det_cfg
    has_legacy_color = "counting_area_color" in det_cfg
    has_legacy_direction = "counting_area_direction" in det_cfg

    counting_areas = det_cfg.get("counting_areas")
    has_valid_modern_areas = isinstance(counting_areas, list) and len(counting_areas) > 0

    # If modern counting_areas is absent or empty, construct it from legacy fields
    if not has_valid_modern_areas and has_legacy_area:
        legacy_points = det_cfg["counting_area"]
        if isinstance(legacy_points, (list, tuple)) and len(legacy_points) >= 3:
            raw_color = det_cfg.get("counting_area_color")
            color = (
                list(raw_color)
                if isinstance(raw_color, (list, tuple)) and len(raw_color) == 3
                else list(DEFAULT_COUNTING_AREA_COLOR)
            )
            direction = str(det_cfg.get("counting_area_direction") or "any").strip().lower()

            try:
                migrated_points = [
                    [int(p[0]), int(p[1])]
                    for p in legacy_points
                    if isinstance(p, (list, tuple)) and len(p) >= 2
                ]
                migrated_color = [int(color[0]), int(color[1]), int(color[2])]
            except (ValueError, TypeError) as exc:
                from system.utils.exception_handler import InvalidConfigError
                raise InvalidConfigError(
                    f"Invalid legacy counting area coordinates or color in '{name or 'camera'}': {exc}"
                ) from exc

            det_cfg["counting_areas"] = [
                {
                    "points": migrated_points,
                    "color": migrated_color,
                    "direction": direction,
                }
            ]
            migrated = True
            _logger.info(f"[LegacyMigrator] Converted single counting_area to counting_areas for '{name or 'camera'}'.")

    # Normalize dataset_create.path: strip trailing camera location so it stores base directory
    if name.startswith("detections."):
        cam_id = name[len("detections."):]
        safe_id = re.sub(r'[^A-Za-z0-9-_]+', '', cam_id)
        dataset_cfg = det_cfg.get("dataset_create")
        if isinstance(dataset_cfg, dict) and "path" in dataset_cfg:
            path_val = str(dataset_cfg["path"]).replace('\\', '/').rstrip('/')
            for suffix in (f"/{cam_id}", f"/{safe_id}"):
                if suffix != "/" and path_val.endswith(suffix):
                    new_base = path_val[:-len(suffix)]
                    dataset_cfg["path"] = new_base or "storage/saved_images"
                    migrated = True
                    _logger.info(f"[LegacyMigrator] Normalized dataset_create.path to base directory for '{name}'.")
                    break

    # Remove all legacy keys from dictionary
    for legacy_key in LEGACY_DETECTION_KEYS:
        if legacy_key in det_cfg:
            det_cfg.pop(legacy_key, None)
            migrated = True

    return det_cfg, migrated


def _merge_legacy_extension_scope(scope: Any) -> bool:
    """
    Rename a legacy `modules` key into the canonical `extensions` key in place.

    Existing entries under `extensions` take precedence over legacy `modules`
    entries with the same extension id.

    Args:
        scope (Any): A configuration mapping that may contain a legacy `modules` key.

    Returns:
        bool: True when the scope was modified.
    """
    if not isinstance(scope, dict) or "modules" not in scope:
        return False

    legacy = scope.pop("modules")
    target = scope.get("extensions")
    if not isinstance(target, dict):
        target = {}
    if isinstance(legacy, dict):
        for extension_id, extension_config in legacy.items():
            target.setdefault(extension_id, extension_config)
    scope["extensions"] = target
    return True


def migrate_legacy_extensions(config_data: Dict[str, Any]) -> bool:
    """
    Migrate legacy `modules` configuration blocks to `extensions`.

    Args:
        config_data (dict): Full configuration dictionary, modified in place.

    Returns:
        bool: True when any legacy block was migrated.
    """
    if not isinstance(config_data, dict):
        return False

    migrated = _merge_legacy_extension_scope(config_data)

    det_default = config_data.get("detection_default")
    if _merge_legacy_extension_scope(det_default):
        migrated = True

    detections = config_data.get("detections")
    if isinstance(detections, dict):
        for cam_cfg in detections.values():
            if _merge_legacy_extension_scope(cam_cfg):
                migrated = True

    return migrated


def migrate_legacy_config(config_data: Dict[str, Any], in_place: bool = True) -> Tuple[Dict[str, Any], bool]:
    """
    Inspect and upgrade all legacy sections across the entire configuration dictionary.

    Args:
        config_data (dict): Application configuration dictionary.
        in_place (bool): If True, modifies the dictionary in-place; otherwise deep-copies.

    Returns:
        tuple[dict, bool]: (Migrated configuration dictionary, was_migrated boolean).
    """
    if not isinstance(config_data, dict):
        return config_data, False

    cfg = config_data if in_place else copy.deepcopy(config_data)
    total_migrated = False

    # 1. Upgrade detection_default
    det_default = cfg.get("detection_default")
    if isinstance(det_default, dict):
        _, migrated = migrate_detection_entry(det_default, name="detection_default")
        if migrated:
            total_migrated = True

    # 2. Upgrade all cameras in detections
    detections = cfg.get("detections")
    if isinstance(detections, dict):
        for cam_name, cam_cfg in detections.items():
            if isinstance(cam_cfg, dict):
                _, migrated = migrate_detection_entry(cam_cfg, name=f"detections.{cam_name}")
                if migrated:
                    total_migrated = True

    # 3. Upgrade users from {username: hash} to {username: {password, role}}
    users = cfg.get("users")
    if isinstance(users, dict):
        for uname, uval in list(users.items()):
            if isinstance(uval, str):
                users[uname] = {"password": uval, "role": "admin"}
                total_migrated = True
            elif isinstance(uval, dict) and "role" not in uval:
                uval["role"] = "admin"
                total_migrated = True
    if "user_roles" in cfg:
        cfg.pop("user_roles", None)
        total_migrated = True

    # 4. Rename legacy extension blocks from `modules` to `extensions`
    if migrate_legacy_extensions(cfg):
        total_migrated = True

    if total_migrated:
        _logger.info("[LegacyMigrator] Successfully migrated legacy configuration fields to modern canonical format.")

    return cfg, total_migrated


def migrate_onboarding(config_data: Dict[str, Any], in_place: bool = True) -> Tuple[Dict[str, Any], bool]:
    """
    Ensure general.onboarding exists for upgraded installations.

    New installs receive onboarding from config.example (install_seed). When the block is
    missing entirely, treat the config as an upgrade and mark onboarding completed.
    
    Args:
        config_data (dict): The configuration data to migrate.
        in_place (bool): If True, modifies the dictionary in-place; otherwise deep-copies.

    Returns:
        tuple[dict, bool]: (Migrated configuration dictionary, was_migrated boolean).
    """
    if not isinstance(config_data, dict):
        return config_data, False

    cfg = config_data if in_place else copy.deepcopy(config_data)
    general = cfg.get("general")
    if not isinstance(general, dict):
        general = {}
        cfg["general"] = general

    if isinstance(general.get("onboarding"), dict) and general["onboarding"].get("state"):
        return cfg, False

    general["onboarding"] = {
        "version": ONBOARDING_VERSION,
        "state": "completed",
        "provenance": "upgraded",
        "scenario": None,
        "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skipped_at": None,
    }
    _logger.info("[OnboardingMigrator] Marked onboarding as completed for upgraded configuration.")
    return cfg, True
