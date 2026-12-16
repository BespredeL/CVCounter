# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Helpers for single- and multi-zone counting areas."""

from __future__ import annotations
from typing import Any, Iterable, Mapping, Sequence

DEFAULT_COUNTING_AREA_COLOR: list[int] = [67, 211, 255]
VALID_ZONE_DIRECTIONS: set[str] = {
    'any',
    'left_to_right',
    'right_to_left',
    'top_to_bottom',
    'bottom_to_top',
    'top_left_to_bottom_right',
    'bottom_left_to_top_right',
    'top_right_to_bottom_left',
    'bottom_right_to_top_left',
}

DIRECTION_VECTORS: dict[str, tuple[float, float]] = {
    'left_to_right': (1.0, 0.0),
    'right_to_left': (-1.0, 0.0),
    'top_to_bottom': (0.0, 1.0),
    'bottom_to_top': (0.0, -1.0),
    'top_left_to_bottom_right': (0.7071, 0.7071),
    'bottom_left_to_top_right': (0.7071, -0.7071),
    'top_right_to_bottom_left': (-0.7071, 0.7071),
    'bottom_right_to_top_left': (-0.7071, -0.7071),
}


class ZoneShapeError(ValueError):
    """A polygon or BGR color could not be parsed. ``index`` is the bad point."""

    def __init__(self, reason: str, index: int | None = None) -> None:
        """
        Initialize the ZoneShapeError.

        Args:
            reason (str): The reason for the error.
            index (int | None): The index of the bad point.
        """
        self.reason = reason
        self.index = index
        super().__init__(reason)


def _as_direction(value: Any) -> str:
    """
    Normalize counting direction string.

    Args:
        value: The value to normalize.

    Returns:
        str: The normalized counting direction string.
    """
    clean = str(value or 'any').strip().lower()
    return clean if clean in VALID_ZONE_DIRECTIONS else 'any'


def parse_bgr_channels(value: Any) -> list[int]:
    """
    Parse a 3-channel BGR sequence.

    Args:
        value: Candidate color.

    Returns:
        list[int]: Channels in 0..255.

    Raises:
        ZoneShapeError: ``shape``, ``type``, or ``range``.
    """
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ZoneShapeError('shape')
    try:
        color = [int(value[0]), int(value[1]), int(value[2])]
    except (TypeError, ValueError):
        raise ZoneShapeError('type')
    if not all(0 <= channel <= 255 for channel in color):
        raise ZoneShapeError('range')
    return color


def parse_polygon_points(value: Any) -> list[list[int]]:
    """
    Parse a polygon of at least three non-negative [x, y] points.

    Args:
        value: Candidate point list.

    Returns:
        list[list[int]]: Validated points.

    Raises:
        ZoneShapeError: ``length``, ``point``, ``type``, or ``range``.
    """
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        raise ZoneShapeError('length')

    points: list[list[int]] = []
    for index, point in enumerate(value):
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ZoneShapeError('point', index)
        try:
            x, y = int(point[0]), int(point[1])
        except (TypeError, ValueError):
            raise ZoneShapeError('type', index)
        if x < 0 or y < 0:
            raise ZoneShapeError('range', index)
        points.append([x, y])
    return points


def _as_color(value: Any, fallback: Sequence[int] | None = None) -> list[int]:
    """
    Normalize a BGR color to three ints in 0..255.

    Args:
        value: The color to normalize.
        fallback: The fallback color to use if the value is invalid.

    Returns:
        The normalized color.
    """
    base = list(fallback) if fallback is not None else list(DEFAULT_COUNTING_AREA_COLOR)
    try:
        return parse_bgr_channels(value)
    except ZoneShapeError:
        return [int(base[0]), int(base[1]), int(base[2])]


def _as_points(value: Any) -> list[list[int]] | None:
    """
    Normalize polygon points; return None if invalid.

    Args:
        value: The points to normalize.

    Returns:
        The normalized points.
        None if the points are invalid.
    """
    try:
        return parse_polygon_points(value)
    except ZoneShapeError:
        return None


def _zone_from_mapping(zone: Mapping[str, Any], fallback_color: Sequence[int]) -> dict[str, Any] | None:
    """
    Build a normalized zone dict from a mapping.

    Args:
        zone: The zone to build from.
        fallback_color: The fallback color to use if the color is invalid.

    Returns:
        The normalized zone. None if the zone is invalid.
    """
    points = _as_points(zone.get('points') or zone.get('counting_area'))
    if points is None:
        return None
    return {
        'points': points,
        'color': _as_color(zone.get('color', zone.get('counting_area_color')), fallback_color),
        'direction': _as_direction(zone.get('direction')),
    }


def normalize_counting_areas(
        source: Mapping[str, Any] | None = None,
        *,
        counting_areas: Any = None,
        counting_area: Any = None,
        counting_area_color: Any = None,
) -> list[dict[str, Any]]:
    """
    Normalize counting zones from config/API/kwargs.

    Prefers ``counting_areas``. Falls back to legacy ``counting_area`` + color.
    Each returned zone is ``{'points': [[x, y], ...], 'color': [B, G, R]}``.

    Args:
        source: The source to normalize.
        counting_areas: The counting areas to normalize.
        counting_area: The counting area to normalize.
        counting_area_color: The counting area color to normalize.

    Returns:
        The normalized counting areas. An empty list if the counting areas are invalid.
    """
    if isinstance(source, list) and counting_areas is None:
        areas_raw = source
        data: Mapping[str, Any] = {}
    else:
        data = source if isinstance(source, Mapping) else {}
        areas_raw = counting_areas if counting_areas is not None else data.get('counting_areas')

    legacy_area = counting_area if counting_area is not None else data.get('counting_area')
    legacy_color = (
        counting_area_color
        if counting_area_color is not None
        else data.get('counting_area_color', DEFAULT_COUNTING_AREA_COLOR)
    )
    fallback_color = _as_color(legacy_color)

    zones: list[dict[str, Any]] = []
    if isinstance(areas_raw, list) and areas_raw:
        for item in areas_raw:
            if isinstance(item, Mapping):
                zone = _zone_from_mapping(item, fallback_color)
            else:
                points = _as_points(item)
                zone = {'points': points, 'color': list(fallback_color), 'direction': 'any'} if points is not None else None
            if zone is not None:
                zones.append(zone)

    if not zones:
        points = _as_points(legacy_area)
        if points is not None:
            zones.append({'points': points, 'color': list(fallback_color), 'direction': 'any'})

    return zones


def areas_to_legacy_fields(areas: Sequence[Mapping[str, Any]]) -> tuple[list[list[int]], list[int]]:
    """
    Return legacy counting_area / counting_area_color from the first zone.

    Args:
        areas: The areas to return the legacy fields from.

    Returns:
        The legacy counting_area and counting_area_color.
    """
    if not areas:
        return [], list(DEFAULT_COUNTING_AREA_COLOR)

    first = areas[0]
    points = _as_points(first.get('points')) or []
    color = _as_color(first.get('color'), DEFAULT_COUNTING_AREA_COLOR)
    return points, color


def areas_for_config(areas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """
    Build config keys for canonical multi-zone storage.

    Args:
        areas: The areas to build the config keys from.

    Returns:
        The config keys containing canonical counting_areas.
    """
    normalized = normalize_counting_areas({'counting_areas': list(areas)})
    return {
        'counting_areas': normalized,
    }


def areas_to_runtime(areas: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """
    Convert normalized areas to runtime tuples for ObjectCounter.

    Args:
        areas: The areas to convert to runtime tuples.

    Returns:
        The runtime tuples.
    """
    runtime: list[dict[str, Any]] = []
    for area in areas:
        points = _as_points(area.get('points'))
        if points is None:
            continue
        runtime.append({
            'points': [(int(x), int(y)) for x, y in points],
            'color': tuple(_as_color(area.get('color'), DEFAULT_COUNTING_AREA_COLOR)),
            'direction': _as_direction(area.get('direction')),
        })
    return runtime
