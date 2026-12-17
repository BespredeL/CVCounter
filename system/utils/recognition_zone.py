# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Helpers for normalized recognition-zone polygons (0..1 coordinates)."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

MIN_ZONE_POINTS = 3


class ZoneValidationError(ValueError):
    """Raised when a recognition-zone polygon cannot be parsed or is invalid."""


def polygon_area(points: Sequence[Sequence[float]]) -> float:
    """
    Calculate the absolute area of a polygon using the shoelace formula.

    Args:
        points: Polygon vertices as (x, y) pairs.

    Returns:
        The polygon area in squared coordinate units.
    """
    if len(points) < MIN_ZONE_POINTS:
        return 0.0
    area = 0.0
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def parse_normalized_zone(value: Any, *, allow_empty: bool = True) -> list[list[float]]:
    """
    Parse a normalized polygon zone from config, form, or JSON payload.

    Coordinates are stored as [[x, y], ...] with values in the 0..1
    range. An empty list (or empty string/None) means "no zone" and is
    returned as [] when allow_empty is true.

    Args:
        value: Candidate zone value: list of points, JSON string, mapping with
            a points key, or empty value.
        allow_empty: Whether an empty zone is accepted.

    Returns:
        Normalized points rounded to six decimal places.

    Raises:
        ZoneValidationError: The value is not a valid polygon zone.
    """
    if value is None:
        value = []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            value = []
        else:
            try:
                value = json.loads(text)
            except (json.JSONDecodeError, TypeError) as exc:
                raise ZoneValidationError("Recognition zone must be valid JSON") from exc
    if isinstance(value, Mapping):
        if "points" in value:
            value = value["points"]
        elif "recognition_zone" in value:
            value = value["recognition_zone"]
        else:
            raise ZoneValidationError("Recognition zone must be a list of points")

    if not isinstance(value, (list, tuple)):
        raise ZoneValidationError("Recognition zone must be a list of points")
    if len(value) == 0:
        if allow_empty:
            return []
        raise ZoneValidationError(f"Recognition zone requires at least {MIN_ZONE_POINTS} points")
    if len(value) < MIN_ZONE_POINTS:
        raise ZoneValidationError(f"Recognition zone requires at least {MIN_ZONE_POINTS} points")

    points: list[list[float]] = []
    for index, point in enumerate(value):
        if isinstance(point, Mapping):
            if "x" not in point or "y" not in point:
                raise ZoneValidationError(f"Recognition zone point {index} requires x and y")
            raw_x, raw_y = point["x"], point["y"]
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            raw_x, raw_y = point
        else:
            raise ZoneValidationError(f"Recognition zone point {index} must be [x, y]")
        if isinstance(raw_x, bool) or isinstance(raw_y, bool):
            raise ZoneValidationError(f"Recognition zone point {index} must be numeric")
        try:
            x, y = float(raw_x), float(raw_y)
        except (TypeError, ValueError) as exc:
            raise ZoneValidationError(f"Recognition zone point {index} must be numeric") from exc
        if not math.isfinite(x) or not math.isfinite(y):
            raise ZoneValidationError(f"Recognition zone point {index} must be finite")
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ZoneValidationError(f"Recognition zone point {index} must be within 0..1")
        points.append([round(x, 6), round(y, 6)])

    if polygon_area(points) <= 1e-9:
        raise ZoneValidationError("Recognition zone polygon area must be greater than zero")
    return points


def normalized_zone_to_pixels(
        zone: Sequence[Sequence[float]],
        width: int,
        height: int,
) -> list[tuple[float, float]] | None:
    """
    Convert normalized zone points to pixel coordinates for a frame size.

    Args:
        zone: Normalized polygon points.
        width: Frame width in pixels.
        height: Frame height in pixels.

    Returns:
        Pixel polygon points, or None when no zone is configured.
    """
    if not zone or width <= 0 or height <= 0:
        return None
    return [(float(x) * width, float(y) * height) for x, y in zone]


def normalized_zone_to_crop_box(
        zone: Sequence[Sequence[float]],
        width: int,
        height: int,
) -> tuple[int, int, int, int] | None:
    """
    Convert a normalized zone polygon to a pixel crop box.

    The box is the smallest integer rectangle that contains the whole polygon,
    so only the marked region is passed to the detector. The polygon itself is
    still used to reject detections whose center falls outside the zone.

    Args:
        zone: Normalized polygon points.
        width: Frame width in pixels.
        height: Frame height in pixels.

    Returns:
        (left, top, right, bottom) in pixels, or None when no zone is configured.
    """
    points = normalized_zone_to_pixels(zone, width, height)
    if points is None:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    left = max(0, min(width, math.floor(min(xs))))
    top = max(0, min(height, math.floor(min(ys))))
    right = max(0, min(width, math.ceil(max(xs))))
    bottom = max(0, min(height, math.ceil(max(ys))))
    return left, top, right, bottom


def point_in_polygon(x: float, y: float, polygon: Sequence[Sequence[float]]) -> bool:
    """
    Test whether a point lies inside or on the boundary of a polygon.

    Args:
        x: Point X coordinate.
        y: Point Y coordinate.
        polygon: Polygon vertices as coordinate pairs.

    Returns:
        True when the point is inside or on the polygon boundary.
    """
    if len(polygon) < MIN_ZONE_POINTS:
        return False
    inside = False
    count = len(polygon)
    epsilon = 1e-9
    for index in range(count):
        x1, y1 = polygon[index]
        x2, y2 = polygon[(index + 1) % count]
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if (
                abs(cross) <= epsilon
                and min(x1, x2) - epsilon <= x <= max(x1, x2) + epsilon
                and min(y1, y2) - epsilon <= y <= max(y1, y2) + epsilon
        ):
            return True
        if (y1 > y) != (y2 > y):
            intersection_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < intersection_x:
                inside = not inside
    return inside
