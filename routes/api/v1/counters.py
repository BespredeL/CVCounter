# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from __future__ import annotations

from typing import Any, Dict

from flask import Response, abort, jsonify, request

from routes.api.v1.blueprint import api_v1_bp
from system.auth.api_auth import api_key_required
from system.services.counter_runtime import (
    counter_status,
    ensure_counter_running,
    get_editor_snapshot_frame,
    live_counter_counts,
    require_detection_location,
    reset_counts,
    set_pause,
    start_counting,
    stop_counter as stop_running_counter,
)
from system.utils.app_context import get_app_context
from system.utils.exception_handler import FrameEncodingError
from system.utils.frame_utils import FrameUtils
from system.utils.redact import mask_url
from system.utils.telemetry import get_telemetry

SNAPSHOT_JPEG_QUALITY: int = 85


@api_v1_bp.route('/counters', methods=['GET'])
@api_key_required(role='read')
def list_counters():
    """
    List all configured counters with current statuses and live count metrics.
    """
    context = get_app_context()
    config = context['config']
    locations = context['locations']
    locations_dict = context['locations_dict']

    items = []
    for loc in locations:
        det_config = config.get(f'detections.{loc}', {}) or {}
        status = counter_status(loc)
        counts = live_counter_counts(loc)

        items.append({
            'id': loc,
            'name': locations_dict.get(loc, loc),
            'status': status,
            'video_source': mask_url(det_config.get('video_path')),
            'weights': det_config.get('weights_path', ''),
            'counts': counts,
        })

    return jsonify({
        'success': True,
        'data': items,
    })


@api_v1_bp.route('/counters/<string:location>', methods=['GET'])
@api_key_required(role='read')
def get_counter_detail(location: str):
    """
    Get detailed runtime metrics and configuration for a specific counter.
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    config = context['config']
    locations_dict = context['locations_dict']

    det_config = config.get(f'detections.{location}', {}) or {}
    status = counter_status(location)
    counts = live_counter_counts(location)

    # `performance` остаётся пустым: счётчик не экспортирует метрики инференса
    perf_info: dict = {}

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'name': locations_dict.get(location, location),
            'status': status,
            'video_source': mask_url(det_config.get('video_path')),
            'weights': det_config.get('weights_path', ''),
            'counting_areas': det_config.get('counting_areas') or det_config.get('counting_area'),
            'counts': counts,
            'performance': perf_info,
        }
    })


@api_v1_bp.route('/counters/<string:location>/start', methods=['POST'])
@api_key_required(role='write')
def start_counter(location: str):
    """
    Start the counter worker thread and inference loop.
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    ensure_counter_running(location)
    object_counters = context['object_counters']
    counter = object_counters.get(location)

    if not counter:
        return jsonify({
            'success': False,
            'error': {
                'code': 'start_failed',
                'message': 'Failed to initialize object counter',
            }
        }), 500

    start_counting(location)

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'status': counter_status(location),
        }
    })


@api_v1_bp.route('/counters/<string:location>/stop', methods=['POST'])
@api_key_required(role='write')
def stop_counter(location: str):
    """
    Stop the counter worker thread and clean up resources.
    """
    location = str(location).strip()
    require_detection_location(location)

    stop_running_counter(location)

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'status': 'stopped',
        }
    })


@api_v1_bp.route('/counters/<string:location>/pause', methods=['POST'])
@api_key_required(role='write')
def pause_counter(location: str):
    """
    Pause or resume the counter.
    Payload (optional): {"action": "pause" | "resume"}
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    object_counters = context['object_counters']

    if location not in object_counters:
        return jsonify({
            'success': False,
            'error': {
                'code': 'counter_not_running',
                'message': 'Counter is not running. Start it first before pausing.',
            }
        }), 400

    counter = object_counters[location]
    body = request.get_json(silent=True) or {}
    is_paused = set_pause(counter, body.get('action'))

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'is_paused': is_paused,
            'status': counter_status(location),
        }
    })


@api_v1_bp.route('/counters/<string:location>/reset', methods=['POST'])
@api_key_required(role='write')
def reset_counter(location: str):
    """
    Reset counts to 0 for a running counter.
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    object_counters = context['object_counters']

    if location not in object_counters:
        return jsonify({
            'success': False,
            'error': {
                'code': 'counter_not_running',
                'message': 'Counter is not running.',
            }
        }), 400

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'counts': reset_counts(location),
        }
    })


@api_v1_bp.route('/counters/<string:location>/batch/new', methods=['POST'])
@api_v1_bp.route('/counters/<string:location>/reset-current', methods=['POST'])
@api_key_required(role='write')
def reset_counter_batch(location: str):
    """
    Complete current production batch: persist batch part metrics to DB (with optional
    manual corrections/defects) and reset current batch counts to 0 while keeping total session counts.

    Payload (optional):
    {
        "correct_count": int,
        "defect_count": int
    }
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    object_counters = context['object_counters']

    if location not in object_counters:
        return jsonify({
            'success': False,
            'error': {
                'code': 'counter_not_running',
                'message': 'Counter is not running. Start it first before resetting batch.',
            }
        }), 400

    counter = object_counters[location]
    body = request.get_json(silent=True) or {}

    try:
        defect_count = int(body.get('defect_count') or 0)
        correct_count = int(body.get('correct_count') or 0)
        if defect_count < 0 or correct_count < 0:
            raise ValueError("Counts must be non-negative")
    except (ValueError, TypeError) as exc:
        return jsonify({
            'success': False,
            'error': {
                'code': 'invalid_payload',
                'message': f'Invalid counts payload: {exc}',
            }
        }), 400

    counter.reset_count_current(
        location=location,
        correct_count=correct_count,
        defect_count=defect_count,
    )
    get_telemetry().track('api_counter_batch_reset', {'location': location})

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'batch_completed': True,
            'counts': counter.get_live_counts(),
        }
    })


@api_v1_bp.route('/counters/<string:location>/save', methods=['POST'])
@api_key_required(role='write')
def save_counter_report(location: str):
    """
    Commit current counts to a saved report in the database.
    Payload (optional):
    {
        "correct_count": int,
        "defect_count": int,
        "custom_fields": dict
    }
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    object_counters = context['object_counters']

    if location not in object_counters:
        return jsonify({
            'success': False,
            'error': {
                'code': 'counter_not_running',
                'message': 'Counter is not running.',
            }
        }), 400

    counter = object_counters[location]
    body = request.get_json(silent=True) or {}

    try:
        defect_count = int(body.get('defect_count') or 0)
        correct_count = int(body.get('correct_count') or 0)
    except (ValueError, TypeError):
        return jsonify({
            'success': False,
            'error': {'code': 'validation_error', 'message': 'defect_count and correct_count must be integers.'},
        }), 400
    if defect_count < 0 or correct_count < 0:
        return jsonify({
            'success': False,
            'error': {'code': 'validation_error', 'message': 'defect_count and correct_count must be non-negative.'},
        }), 400
    custom_fields = body.get('custom_fields') or {}

    result = counter.save_count(
        location=location,
        correct_count=correct_count,
        defect_count=defect_count,
        custom_fields=custom_fields,
        active=1,
    )
    get_telemetry().track('report_created', {'location': location})

    return jsonify({
        'success': True,
        'data': {
            'id': location,
            'saved': result,
            'counts': counter.get_live_counts(),
        }
    })


@api_v1_bp.route('/counters/<string:location>/snapshot', methods=['GET'])
@api_key_required(role='read')
def get_counter_snapshot(location: str):
    """
    Get a snapshot frame (JPEG) from the camera or active counter.
    Query params:
        annotated: bool (default false; if true and counter running, returns frame with boxes)
    """
    location = str(location).strip()
    require_detection_location(location)

    context = get_app_context()
    object_counters = context['object_counters']
    annotated = request.args.get('annotated', '').lower() in ('1', 'true', 'yes')

    frame = None
    if location in object_counters:
        counter = object_counters[location]
        cached_source = counter.cached_source_frame()
        if annotated:
            if hasattr(counter, 'get_annotated_frame'):
                frame = counter.get_annotated_frame()
            elif counter.frame is not None:
                frame = counter.frame.copy()
        elif cached_source is not None:
            frame = cached_source.copy()
        elif hasattr(counter, 'get_source_frame'):
            frame = counter.get_source_frame()

    if frame is None:
        try:
            frame = get_editor_snapshot_frame(location)
        except Exception:
            frame = None

    if frame is None:
        return jsonify({
            'success': False,
            'error': {
                'code': 'frame_unavailable',
                'message': 'Unable to capture frame from video source',
            }
        }), 503

    try:
        quality_arg = request.args.get('quality', type=int)
        quality = SNAPSHOT_JPEG_QUALITY if quality_arg is None else max(1, min(100, quality_arg))
        payload = FrameUtils.encode_jpeg(frame, quality)
    except FrameEncodingError:
        return jsonify({
            'success': False,
            'error': {
                'code': 'encode_failed',
                'message': 'Failed to encode frame as JPEG',
            }
        }), 500

    return Response(payload, mimetype='image/jpeg')
