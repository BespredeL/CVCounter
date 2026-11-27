# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import json
from typing import Any, Optional
from flask import abort, request
from werkzeug.exceptions import BadRequest

from system.utils.logger import Logger
from system.utils.counting_area import ZoneShapeError, _as_direction, parse_bgr_channels, parse_polygon_points


class ValidationError(Exception):
    """Custom exception for validation errors."""

    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.field = field


class RequestValidator:
    """Utility class for validating request data."""

    def __init__(self):
        self.logger = Logger()

    @staticmethod
    def validate_integer(value: Any, field_name: str, min_value: Optional[int] = None,
                         max_value: Optional[int] = None, required: bool = True) -> int:
        """
        Validate and convert a value to integer.
        
        Args:
            value: Value to validate
            field_name: Name of the field for error messages
            min_value: Minimum allowed value
            max_value: Maximum allowed value
            required: Whether the field is required
        
        Returns:
            int: Validated integer value
        
        Raises:
            ValidationError: If validation fails
        """
        if value is None or value == '':
            if required:
                raise ValidationError(f"Field '{field_name}' is required", field_name)
            return 0

        if isinstance(value, bool):
            raise ValidationError(f"Field '{field_name}' must be an integer", field_name)

        try:
            int_value = int(value)
        except (ValueError, TypeError):
            raise ValidationError(f"Field '{field_name}' must be an integer", field_name)

        if min_value is not None and int_value < min_value:
            raise ValidationError(
                f"Field '{field_name}' must be at least {min_value}", field_name
            )

        if max_value is not None and int_value > max_value:
            raise ValidationError(
                f"Field '{field_name}' must be at most {max_value}", field_name
            )

        return int_value

    @staticmethod
    def validate_string(value: Any, field_name: str, max_length: Optional[int] = None,
                        required: bool = True, allow_empty: bool = True) -> str:
        """
        Validate and convert a value to string.
        
        Args:
            value: Value to validate
            field_name: Name of the field for error messages
            max_length: Maximum allowed length
            required: Whether the field is required
            allow_empty: Whether empty strings are allowed
        
        Returns:
            str: Validated string value
        
        Raises:
            ValidationError: If validation fails
        """
        if value is None:
            if required:
                raise ValidationError(f"Field '{field_name}' is required", field_name)
            return ""

        str_value = str(value).strip()

        if not allow_empty and str_value == "":
            if required:
                raise ValidationError(f"Field '{field_name}' cannot be empty", field_name)
            return ""

        if max_length is not None and len(str_value) > max_length:
            raise ValidationError(
                f"Field '{field_name}' must be at most {max_length} characters", field_name
            )

        return str_value

    @staticmethod
    def validate_json_string(value: Any, field_name: str, required: bool = False) -> dict:
        """
        Validate and parse a JSON string.
        
        Args:
            value: JSON string to validate
            field_name: Name of the field for error messages
            required: Whether the field is required
        
        Returns:
            dict: Parsed JSON object
        
        Raises:
            ValidationError: If validation fails
        """
        if value is None or value == '':
            if required:
                raise ValidationError(f"Field '{field_name}' is required", field_name)
            return {}

        if not isinstance(value, str):
            raise ValidationError(f"Field '{field_name}' must be a string", field_name)

        try:
            parsed = json.loads(value)
            if not isinstance(parsed, dict):
                raise ValidationError(f"Field '{field_name}' must be a JSON object", field_name)
            return parsed
        except json.JSONDecodeError as e:
            raise ValidationError(f"Field '{field_name}' contains invalid JSON: {str(e)}", field_name)

    @staticmethod
    def validate_location(location: str, available_locations: list[str]) -> str:
        """
        Validate that location exists in available locations.
        
        Args:
            location: Location identifier to validate
            available_locations: List of available location identifiers
        
        Returns:
            str: Validated location identifier
        
        Raises:
            ValidationError: If validation fails
        """
        if not location:
            raise ValidationError("Location is required", "location")

        if location not in available_locations:
            raise ValidationError(
                f"Location '{location}' is not available", "location"
            )

        return location

    @staticmethod
    def validate_page_number(page: Any, field_name: str = "page") -> int:
        """
        Validate page number for pagination.
        
        Args:
            page: Page number to validate
            field_name: Name of the field for error messages
        
        Returns:
            int: Validated page number (minimum 1)
        
        Raises:
            ValidationError: If validation fails
        """
        if page is None:
            return 1

        try:
            page_int = int(page)
        except (ValueError, TypeError):
            raise ValidationError(f"Field '{field_name}' must be an integer", field_name)

        if page_int < 1:
            return 1

        return page_int


def validate_save_count_request(location: str, available_locations: list[str]) -> dict[str, Any]:
    """
    Validate request data for save_count endpoint.
    
    Args:
        location: Location identifier
        available_locations: List of available locations
    
    Returns:
        dict: Validated data with keys: location, correct_count, defect_count, custom_fields
    
    Raises:
        ValidationError: If validation fails
    """
    validator = RequestValidator()

    # Validate location
    validated_location = validator.validate_location(location, available_locations)

    # Extract request payload (form data or JSON)
    data = request.get_json(silent=True) if request.is_json else (request.form or {})

    # Validate counts (must be non-negative integers; default to 0 if not provided)
    correct_count = validator.validate_integer(
        data.get('correct_count'),
        'correct_count',
        min_value=-9999999,
        max_value=9999999,
        required=False
    )

    defect_count = validator.validate_integer(
        data.get('defect_count'),
        'defect_count',
        min_value=0,
        max_value=9999999,
        required=False
    )

    # Validate custom_fields (optional JSON string or dict)
    raw_custom_fields = data.get('custom_fields', '')
    if isinstance(raw_custom_fields, dict):
        custom_fields = raw_custom_fields
    else:
        custom_fields = validator.validate_json_string(str(raw_custom_fields or ''), 'custom_fields', required=False)

    return {
        'location': validated_location,
        'correct_count': correct_count,
        'defect_count': defect_count,
        'custom_fields': json.dumps(custom_fields) if custom_fields else ""
    }


def validate_reset_count_current_request(location: str, available_locations: list[str]) -> dict[str, Any]:
    """
    Validate request data for reset_count_current endpoint.
    
    Args:
        location: Location identifier
        available_locations: List of available locations
    
    Returns:
        dict: Validated data with keys: location, correct_count, defect_count
    
    Raises:
        ValidationError: If validation fails
    """
    validator = RequestValidator()

    # Validate location
    validated_location = validator.validate_location(location, available_locations)

    # Extract request payload (form data or JSON)
    data = request.get_json(silent=True) if request.is_json else (request.form or {})

    # Validate counts (must be non-negative integers; default to 0 if not provided)
    correct_count = validator.validate_integer(
        data.get('correct_count'),
        'correct_count',
        min_value=-9999999,
        max_value=9999999,
        required=False
    )

    defect_count = validator.validate_integer(
        data.get('defect_count'),
        'defect_count',
        min_value=0,
        max_value=9999999,
        required=False
    )

    return {
        'location': validated_location,
        'correct_count': correct_count,
        'defect_count': defect_count
    }


def validate_pending_counts_request(location: str, available_locations: list[str]) -> dict[str, Any]:
    """
    Validate request data for update_pending_counts endpoint.

    Args:
        location: Location identifier
        available_locations: List of available locations

    Returns:
        dict: Validated data with keys: location, correct_count, defect_count

    Raises:
        ValidationError: If validation fails
    """
    validator = RequestValidator()

    validated_location = validator.validate_location(location, available_locations)

    data = request.get_json(silent=True)
    if data is None:
        data = request.form
    if not data:
        raise ValidationError("Request must contain form or JSON data")

    correct_count = validator.validate_integer(
        data.get('correct_count'),
        'correct_count',
        min_value=-9999999,
        max_value=9999999,
        required=True
    )

    defect_count = validator.validate_integer(
        data.get('defect_count'),
        'defect_count',
        min_value=0,
        max_value=9999999,
        required=True
    )

    return {
        'location': validated_location,
        'correct_count': correct_count,
        'defect_count': defect_count,
    }


def _validate_polygon_points(area: Any, label: str) -> list[list[int]]:
    """
    Validate a single polygon point list.

    Args:
        area: The area to validate.
        label: The label to use for error messages.

    Returns:
        The validated area.
    """
    if not isinstance(area, list):
        raise ValidationError(f'{label} must be a list of at least 3 points')
    try:
        return parse_polygon_points(area)
    except ZoneShapeError as exc:
        if exc.reason == 'length':
            raise ValidationError(f'{label} must be a list of at least 3 points')
        if exc.reason == 'point':
            raise ValidationError(f'{label}[{exc.index}] must be [x, y]')
        if exc.reason == 'type':
            raise ValidationError(f'{label}[{exc.index}] coordinates must be integers')
        raise ValidationError(f'{label}[{exc.index}] coordinates must be non-negative')


def normalize_color_value(color: Any, label: str = 'color') -> list[int]:
    """
    Normalize and validate a color value into a BGR integer list [B, G, R].
    Accepts hex strings ('#RRGGBB' or '#RGB') or 3-element BGR sequences.

    Args:
        color: The color value to normalize (list, tuple, or hex str).
        label: The field label for error messages.

    Returns:
        list[int]: [B, G, R] color components (0-255).

    Raises:
        ValidationError: If format is invalid or values are out of range.
    """
    if isinstance(color, str):
        hex_str = color.strip()
        if hex_str.startswith('#'):
            hex_str = hex_str[1:]
        if len(hex_str) == 3:
            hex_str = ''.join(c * 2 for c in hex_str)
        if len(hex_str) == 6:
            try:
                r = int(hex_str[0:2], 16)
                g = int(hex_str[2:4], 16)
                b = int(hex_str[4:6], 16)
                return [b, g, r]
            except ValueError:
                raise ValidationError(f'{label} contains invalid hex characters')
        raise ValidationError(f'{label} must be a valid hex color string (e.g. #FF00FF) or 3-element BGR list')

    try:
        return parse_bgr_channels(color)
    except ZoneShapeError as exc:
        if exc.reason == 'shape':
            raise ValidationError(f'{label} must be a list of 3 integers (BGR) or hex string')
        if exc.reason == 'type':
            raise ValidationError(f'{label} values must be integers')
        raise ValidationError(f'{label} values must be between 0 and 255')


def validate_counting_area_payload(data: dict[str, Any]) -> dict[str, Any]:
    """
    Validate JSON payload for counting area save.

    Accepts multi-zone ``counting_areas`` and/or legacy single ``counting_area``.

    Args:
        data: Parsed JSON body.

    Returns:
        dict: Validated counting_areas plus legacy counting_area / counting_area_color.

    Raises:
        ValidationError: If validation fails.
    """
    if not isinstance(data, dict):
        raise ValidationError('Request body must be a JSON object')

    areas_raw = data.get('counting_areas')
    validated_areas: list[dict[str, Any]] = []

    if isinstance(areas_raw, list) and areas_raw:
        for index, item in enumerate(areas_raw):
            label = f'counting_areas[{index}]'
            if isinstance(item, dict):
                points = _validate_polygon_points(item.get('points'), f'{label}.points')
                color = item.get('color', data.get('counting_area_color'))
                if color is None:
                    color = [67, 211, 255]
                try:
                    direction = _as_direction(item.get('direction'))
                except ZoneShapeError as exc:
                    raise ValidationError(f'{label}.direction must be a valid direction') from exc
                validated_areas.append({
                    'points': points,
                    'color': normalize_color_value(color, f'{label}.color'),
                    'direction': direction,
                })
            else:
                points = _validate_polygon_points(item, label)
                color = data.get('counting_area_color', [67, 211, 255])
                validated_areas.append({
                    'points': points,
                    'color': normalize_color_value(color, 'counting_area_color'),
                    'direction': 'any',
                })
    else:
        area = data.get('counting_area')
        points = _validate_polygon_points(area, 'counting_area')
        color = data.get('counting_area_color', [67, 211, 255])
        try:
            direction = _as_direction(data.get('direction'))
        except ZoneShapeError as exc:
            raise ValidationError('direction must be a valid direction') from exc
        validated_areas.append({
            'points': points,
            'color': normalize_color_value(color, 'counting_area_color'),
            'direction': direction,
        })

    first = validated_areas[0]
    return {
        'counting_areas': validated_areas,
        'counting_area': first['points'],
        'counting_area_color': first['color'],
    }


def validate_report_list_request() -> dict[str, Any]:
    """
    Validate request data for report_list endpoint.
    
    Returns:
        dict: Validated data with key: page
    
    Raises:
        ValidationError: If validation fails
    """
    validator = RequestValidator()

    page = validator.validate_page_number(request.args.get('page', 1))

    return {
        'page': page
    }
