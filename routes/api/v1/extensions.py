"""REST API for discovering and controlling CVCounter extensions."""
from __future__ import annotations

from flask import abort, jsonify, request

from routes.api.v1.blueprint import api_v1_bp
from system.auth.api_auth import api_key_required
from system.utils.app_context import get_app_context


def _manager():
    context = get_app_context()
    manager = context.get("extension_manager") if context else None
    if manager is None:
        abort(503, description="Extension system is not available")
    return manager


def _error_response(code: str, message: str, status: int):
    return jsonify({
        "success": False,
        "error": {"code": code, "message": message},
    }), status


def _set_extension_enabled(extension_id: str, enabled: bool):
    manager = _manager()
    if manager.get(extension_id) is None:
        abort(404, description=f"Unknown extension '{extension_id}'")
    if extension_id in manager.settings_registry.settings_errors:
        return _error_response("extension_schema_invalid", manager.settings_registry.settings_errors[extension_id], 400)

    context = get_app_context()
    config = context.get("config") if context else None
    if config is None or not all(hasattr(config, attr) for attr in ("set", "save_config", "read_config")):
        abort(503, description="Configuration manager is not available")

    previous = config.read_config()
    previous_enabled = bool(previous.get("extensions", {}).get(extension_id, {}).get("enabled", False))
    if previous_enabled == enabled:
        if enabled:
            return _start_enabled_extension(manager, extension_id)
        return jsonify({"success": True, "data": {"id": extension_id, "enabled": enabled, "status": "disabled"}})

    if not enabled:
        try:
            if not manager.stop_extension(extension_id, timeout=5.0):
                return _error_response("extension_stop_timeout", "Extension did not stop; enabled state was not changed", 409)
        except KeyError:
            pass

    candidate = dict(previous)
    extension_configs = dict(candidate.get("extensions", {}))
    extension_config = dict(extension_configs.get(extension_id, {}))
    extension_config["enabled"] = enabled
    extension_configs[extension_id] = extension_config
    candidate["extensions"] = extension_configs
    errors = manager.validate_settings(candidate, extension_ids={extension_id})
    if errors:
        return _error_response("extension_validation_failed", "; ".join(errors), 400)

    try:
        config.set(f"extensions.{extension_id}.enabled", enabled)
        config.save_config()
        manager.configure(config.read_config())
    except Exception:
        try:
            config.set(f"extensions.{extension_id}.enabled", previous_enabled)
            config.save_config()
            manager.configure(config.read_config())
        except Exception:
            pass
        return _error_response("extension_config_save_failed", "Could not persist extension state", 500)

    manager.publish_event(
        "extension.enabled" if enabled else "extension.disabled",
        {"extension_id": extension_id},
        source_extension=extension_id,
    )
    if enabled:
        return _start_enabled_extension(manager, extension_id)
    return jsonify({"success": True, "data": {"id": extension_id, "enabled": False, "status": "stopped"}})


def _start_enabled_extension(manager, extension_id: str):
    """Start an extension that is already marked enabled. Already-running is success."""
    try:
        manager.start_extension(extension_id)
    except RuntimeError as exc:
        if "already running" in str(exc):
            return jsonify({"success": True, "data": {"id": extension_id, "enabled": True, "status": "running"}})
        return _error_response("extension_conflict", str(exc), 409)
    except ValueError as exc:
        return _error_response("extension_validation_failed", str(exc), 400)
    except Exception:
        return _error_response("extension_start_failed", "Extension was enabled but could not be started", 500)
    manager.publish_event("extension.start_requested", {"extension_id": extension_id})
    _ensure_linked_counters()
    return jsonify({"success": True, "data": {"id": extension_id, "enabled": True, "status": "starting"}}), 202


@api_v1_bp.route("/extensions", methods=["GET"])
@api_key_required(role="read")
def list_extensions():
    """List discovered extensions and their runtime states."""
    manager = _manager()
    return jsonify({
        "success": True,
        "data": manager.list_extensions(),
    })


@api_v1_bp.route("/extensions/<string:extension_id>", methods=["GET"])
@api_key_required(role="read")
def get_extension(extension_id: str):
    """Get one extension's manifest metadata, state, and frame delivery metrics."""
    manager = _manager()
    descriptor = manager.get(extension_id)
    if descriptor is None:
        abort(404, description=f"Unknown extension '{extension_id}'")
    item = next((value for value in manager.list_extensions() if value["id"] == extension_id), None)
    if item is None:
        abort(404, description=f"Unknown extension '{extension_id}'")
    item["description"] = descriptor.manifest.description
    item["entrypoint"] = descriptor.manifest.entrypoint
    item["settings_schema_error"] = manager.settings_registry.settings_errors.get(extension_id)
    item["frame_stats"] = manager.frame_stats().get(extension_id)
    return jsonify({"success": True, "data": item})


@api_v1_bp.route("/extensions/<string:extension_id>/enable", methods=["POST"])
@api_key_required(role="admin")
def enable_extension(extension_id: str):
    """Persistently enable an extension; start remains an explicit separate action."""
    return _set_extension_enabled(extension_id, True)


@api_v1_bp.route("/extensions/<string:extension_id>/disable", methods=["POST"])
@api_key_required(role="admin")
def disable_extension(extension_id: str):
    """Stop and persistently disable an extension."""
    return _set_extension_enabled(extension_id, False)


@api_v1_bp.route("/extensions/<string:extension_id>/start", methods=["POST"])
@api_key_required(role="admin")
def start_extension(extension_id: str):
    """Start an enabled extension."""
    manager = _manager()
    try:
        manager.start_extension(extension_id)
    except KeyError as exc:
        abort(404, description=str(exc))
    except ValueError as exc:
        return _error_response("extension_validation_failed", str(exc), 400)
    except RuntimeError as exc:
        return _error_response("extension_conflict", str(exc), 409)
    except Exception:
        return _error_response("extension_start_failed", "Extension could not be started", 500)
    manager.publish_event("extension.start_requested", {"extension_id": extension_id})
    _ensure_linked_counters()
    return jsonify({"success": True, "data": {"id": extension_id, "status": "starting"}}), 202


def _ensure_linked_counters():
    """Start linked frame-source counters for running counters after extension start."""
    from system.services.counter_runtime import ensure_linked_counters_for_running
    ensure_linked_counters_for_running()


@api_v1_bp.route("/extensions/<string:extension_id>/stop", methods=["POST"])
@api_key_required(role="admin")
def stop_extension(extension_id: str):
    """Request a cooperative extension stop."""
    manager = _manager()
    body = request.get_json(silent=True) or {}
    timeout = body.get("timeout", 5.0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 60:
        return _error_response("invalid_payload", "timeout must be between 0 and 60 seconds", 400)
    try:
        stopped = manager.stop_extension(extension_id, timeout=float(timeout))
    except KeyError as exc:
        abort(404, description=str(exc))
    if not stopped:
        return _error_response("extension_stop_timeout", "Extension did not stop within the requested timeout", 409)
    manager.publish_event("extension.stop_requested", {"extension_id": extension_id})
    return jsonify({"success": True, "data": {"id": extension_id, "status": "stopped"}})


@api_v1_bp.route("/extensions/<string:extension_id>/restart", methods=["POST"])
@api_key_required(role="admin")
def restart_extension(extension_id: str):
    """Stop and start an enabled extension."""
    manager = _manager()
    body = request.get_json(silent=True) or {}
    timeout = body.get("timeout", 5.0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 60:
        return _error_response("invalid_payload", "timeout must be between 0 and 60 seconds", 400)
    try:
        manager.restart_extension(extension_id, timeout=float(timeout))
    except KeyError as exc:
        abort(404, description=str(exc))
    except ValueError as exc:
        return _error_response("extension_validation_failed", str(exc), 400)
    except RuntimeError as exc:
        return _error_response("extension_conflict", str(exc), 409)
    except Exception:
        return _error_response("extension_restart_failed", "Extension could not be restarted", 500)
    manager.publish_event("extension.restart_requested", {"extension_id": extension_id})
    _ensure_linked_counters()
    return jsonify({"success": True, "data": {"id": extension_id, "status": "starting"}}), 202


@api_v1_bp.route("/extensions/events", methods=["GET"])
@api_key_required(role="read")
def list_extension_events():
    """Poll recent core/extension events using an increasing event ID cursor."""
    manager = _manager()
    try:
        after_id = request.args.get("after_id", default=0, type=int)
        limit = request.args.get("limit", default=100, type=int)
        events = manager.get_events(after_id=after_id, limit=limit)
    except ValueError as exc:
        return _error_response("invalid_query", str(exc), 400)
    return jsonify({
        "success": True,
        "data": events,
        "meta": {
            "next_after_id": events[-1]["id"] if events else after_id,
            "event_bus": manager.event_bus.stats(),
        },
    })


@api_v1_bp.route("/extensions/frames/stats", methods=["GET"])
@api_key_required(role="read")
def extension_frame_stats():
    """Get per-extension frame queue delivery and drop counters."""
    return jsonify({"success": True, "data": _manager().frame_stats()})
