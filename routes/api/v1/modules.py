"""REST API for discovering and controlling CVCounter extension modules."""
from __future__ import annotations

from flask import abort, jsonify, request

from routes.api.v1.blueprint import api_v1_bp
from system.auth.api_auth import api_key_required
from system.utils.app_context import get_app_context


def _manager():
    context = get_app_context()
    manager = context.get("module_manager") if context else None
    if manager is None:
        abort(503, description="Module system is not available")
    return manager


def _error_response(code: str, message: str, status: int):
    return jsonify({
        "success": False,
        "error": {"code": code, "message": message},
    }), status


@api_v1_bp.route("/modules", methods=["GET"])
@api_key_required(role="read")
def list_modules():
    """List discovered modules and their runtime states."""
    manager = _manager()
    return jsonify({
        "success": True,
        "data": manager.list_modules(),
    })


@api_v1_bp.route("/modules/<string:module_id>", methods=["GET"])
@api_key_required(role="read")
def get_module(module_id: str):
    """Get one module's manifest metadata, state, and frame delivery metrics."""
    manager = _manager()
    descriptor = manager.get(module_id)
    if descriptor is None:
        abort(404, description=f"Unknown module '{module_id}'")
    item = next((value for value in manager.list_modules() if value["id"] == module_id), None)
    if item is None:
        abort(404, description=f"Unknown module '{module_id}'")
    item["description"] = descriptor.manifest.description
    item["entrypoint"] = descriptor.manifest.entrypoint
    item["settings_schema_error"] = manager.settings_registry.settings_errors.get(module_id)
    item["frame_stats"] = manager.frame_stats().get(module_id)
    return jsonify({"success": True, "data": item})




def _set_module_enabled(module_id: str, enabled: bool):
    manager = _manager()
    if manager.get(module_id) is None:
        abort(404, description=f"Unknown module '{module_id}'")
    if module_id in manager.settings_registry.settings_errors:
        return _error_response("module_schema_invalid", manager.settings_registry.settings_errors[module_id], 400)

    context = get_app_context()
    config = context.get("config") if context else None
    if config is None or not all(hasattr(config, attr) for attr in ("set", "save_config", "read_config")):
        abort(503, description="Configuration manager is not available")

    previous = config.read_config()
    previous_enabled = bool(previous.get("modules", {}).get(module_id, {}).get("enabled", False))
    if previous_enabled == enabled:
        return jsonify({"success": True, "data": {"id": module_id, "enabled": enabled}})

    if not enabled:
        try:
            if not manager.stop_module(module_id, timeout=5.0):
                return _error_response("module_stop_timeout", "Module did not stop; enabled state was not changed", 409)
        except KeyError:
            pass

    candidate = dict(previous)
    module_configs = dict(candidate.get("modules", {}))
    module_config = dict(module_configs.get(module_id, {}))
    module_config["enabled"] = enabled
    module_configs[module_id] = module_config
    candidate["modules"] = module_configs
    errors = manager.validate_settings(candidate, module_ids={module_id})
    if errors:
        return _error_response("module_validation_failed", "; ".join(errors), 400)

    try:
        config.set(f"modules.{module_id}.enabled", enabled)
        config.save_config()
        manager.configure(config.read_config())
    except Exception:
        try:
            config.set(f"modules.{module_id}.enabled", previous_enabled)
            config.save_config()
            manager.configure(config.read_config())
        except Exception:
            pass
        return _error_response("module_config_save_failed", "Could not persist module state", 500)

    manager.publish_event(
        "module.enabled" if enabled else "module.disabled",
        {"module_id": module_id},
        source_module=module_id,
    )
    return jsonify({"success": True, "data": {"id": module_id, "enabled": enabled}})


@api_v1_bp.route("/modules/<string:module_id>/enable", methods=["POST"])
@api_key_required(role="admin")
def enable_module(module_id: str):
    """Persistently enable a module; start remains an explicit separate action."""
    return _set_module_enabled(module_id, True)


@api_v1_bp.route("/modules/<string:module_id>/disable", methods=["POST"])
@api_key_required(role="admin")
def disable_module(module_id: str):
    """Stop and persistently disable a module."""
    return _set_module_enabled(module_id, False)


@api_v1_bp.route("/modules/<string:module_id>/start", methods=["POST"])
@api_key_required(role="admin")
def start_module(module_id: str):
    """Start an enabled module."""
    manager = _manager()
    try:
        manager.start_module(module_id)
    except KeyError as exc:
        abort(404, description=str(exc))
    except ValueError as exc:
        return _error_response("module_validation_failed", str(exc), 400)
    except RuntimeError as exc:
        return _error_response("module_conflict", str(exc), 409)
    except Exception:
        return _error_response("module_start_failed", "Module could not be started", 500)
    manager.publish_event("module.start_requested", {"module_id": module_id})
    return jsonify({"success": True, "data": {"id": module_id, "status": "starting"}}), 202


@api_v1_bp.route("/modules/<string:module_id>/stop", methods=["POST"])
@api_key_required(role="admin")
def stop_module(module_id: str):
    """Request a cooperative module stop."""
    manager = _manager()
    body = request.get_json(silent=True) or {}
    timeout = body.get("timeout", 5.0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 60:
        return _error_response("invalid_payload", "timeout must be between 0 and 60 seconds", 400)
    try:
        stopped = manager.stop_module(module_id, timeout=float(timeout))
    except KeyError as exc:
        abort(404, description=str(exc))
    if not stopped:
        return _error_response("module_stop_timeout", "Module did not stop within the requested timeout", 409)
    manager.publish_event("module.stop_requested", {"module_id": module_id})
    return jsonify({"success": True, "data": {"id": module_id, "status": "stopped"}})


@api_v1_bp.route("/modules/<string:module_id>/restart", methods=["POST"])
@api_key_required(role="admin")
def restart_module(module_id: str):
    """Stop and start an enabled module."""
    manager = _manager()
    body = request.get_json(silent=True) or {}
    timeout = body.get("timeout", 5.0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 60:
        return _error_response("invalid_payload", "timeout must be between 0 and 60 seconds", 400)
    try:
        manager.restart_module(module_id, timeout=float(timeout))
    except KeyError as exc:
        abort(404, description=str(exc))
    except ValueError as exc:
        return _error_response("module_validation_failed", str(exc), 400)
    except RuntimeError as exc:
        return _error_response("module_conflict", str(exc), 409)
    except Exception:
        return _error_response("module_restart_failed", "Module could not be restarted", 500)
    manager.publish_event("module.restart_requested", {"module_id": module_id})
    return jsonify({"success": True, "data": {"id": module_id, "status": "starting"}}), 202


@api_v1_bp.route("/modules/events", methods=["GET"])
@api_key_required(role="read")
def list_module_events():
    """Poll recent core/module events using an increasing event ID cursor."""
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


@api_v1_bp.route("/modules/frames/stats", methods=["GET"])
@api_key_required(role="read")
def module_frame_stats():
    """Get per-module frame queue delivery and drop counters."""
    return jsonify({"success": True, "data": _manager().frame_stats()})
