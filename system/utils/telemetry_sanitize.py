# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import os
import re
from typing import Any, Optional
from urllib.parse import urlparse

_URL_RE = re.compile(
    r'(?i)\b(?:rtsp|rtsps|http|https|ftp)://'
    r'(?:[^\s/@]+@)?'
    r'[^\s\'"<>]+'
)
_CREDENTIAL_RE = re.compile(
    r'(?i)\b(password|passwd|pwd|secret_key|hmac_secret|api[_-]?key|bearer|token|auth|authorization|jwt|access[_-]?token|refresh[_-]?token)\s*[=:]\s*\S+'
)
_PATH_HINT_RE = re.compile(
    r'(?i)(?:'
    r'[A-Za-z]:[\\/][^\s\'"]{0,200}'
    r'|\\\\[^\s\'"\\]+\\[^\s\'"]{0,200}'
    r'|/(?:app|bin|etc|home|media|mnt|opt|proc|root|run|srv|storage|tmp|usr|var|Users|www|config)'
    r'(?=[\\/\s\'"]|$)[^\s\'"]{0,200}'
    r')'
)

_SENSITIVE_KEY_TOKENS = (
    'password', 'passwd', 'secret', 'token', 'video_path', 'uri', 'url',
    'auth', 'bearer', 'cookie', 'jwt', 'api_key', 'apikey', 'credential',
)

_PROJECT_ROOT_CACHE: Optional[str] = None


def _get_project_root_prefix() -> str:
    """Return normalized absolute project root path (cached)."""
    global _PROJECT_ROOT_CACHE
    if _PROJECT_ROOT_CACHE is None:
        try:
            from system.utils.paths import get_project_root
            root = get_project_root()
            _PROJECT_ROOT_CACHE = os.path.normcase(os.path.abspath(root)).rstrip('\\/') if root else ''
        except Exception:
            _PROJECT_ROOT_CACHE = ''
    return _PROJECT_ROOT_CACHE


def relativize_project_path(raw_path: str) -> str:
    """
    Convert an absolute path inside the repository into ``<app>/relative/path``.

    Preserves module names in stack traces while never leaking host directories
    or usernames.
    """
    if not raw_path:
        return ''
    root = _get_project_root_prefix()
    if not root:
        return os.path.basename(raw_path)
    norm_raw = os.path.normcase(os.path.abspath(raw_path))
    if norm_raw == root:
        return '<app>'
    if norm_raw.startswith(root + os.sep):
        rel = os.path.abspath(raw_path)[len(root) + 1:].replace('\\', '/')
        return f'<app>/{rel}'
    return raw_path


def _mask_project_paths_in_text(text: str) -> str:
    """Replace occurrences of the project root directory with ``<app>``."""
    try:
        from system.utils.paths import get_project_root
        raw_root = get_project_root()
    except Exception:
        return text
    if not raw_root:
        return text
    root_abs = os.path.abspath(raw_root).rstrip('\\/')
    variants = {root_abs, root_abs.replace('\\', '/'), root_abs.replace('/', '\\')}
    cleaned = text
    for variant in variants:
        if not variant:
            continue
        pattern = re.compile(re.escape(variant), re.IGNORECASE)
        cleaned = pattern.sub('<app>', cleaned)
    return cleaned


def sanitize_page_path(raw_url: Optional[str], max_chars: int = 200) -> str:
    """
    Strip scheme, host, credentials and query string from a URL, leaving only
    the pathname so client JS errors retain which page broke safely.
    """
    if not raw_url:
        return ''
    text = str(raw_url).strip()
    try:
        parsed = urlparse(text)
        path = parsed.path or text
    except Exception:
        path = text.split('?', 1)[0].split('#', 1)[0]
    path = _URL_RE.sub('[REDACTED_URL]', path)
    path = _CREDENTIAL_RE.sub(r'\1=[REDACTED]', path)
    if not path.startswith('/') and path != '[REDACTED_URL]':
        path = '/' + path.lstrip('/')
    if len(path) > max_chars:
        path = path[:max_chars]
    return path


def sanitize_text(text: Optional[str], max_chars: int = 8000) -> str:
    """
    Strip credentials, stream URLs and host path hints from free-form text.
    Project-relative paths are preserved as ``<app>/...`` so stack traces remain
    actionable.
    """
    if not text:
        return ''
    cleaned = str(text)
    cleaned = _URL_RE.sub('[REDACTED_URL]', cleaned)
    cleaned = _CREDENTIAL_RE.sub(r'\1=[REDACTED]', cleaned)
    cleaned = _mask_project_paths_in_text(cleaned)
    cleaned = _PATH_HINT_RE.sub('[REDACTED_PATH]', cleaned)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + '...[truncated]'
    return cleaned


def _sanitize_list_item(item: Any, depth: int) -> Any:
    if isinstance(item, str):
        return sanitize_text(item, max_chars=200)
    if isinstance(item, (int, float, bool)) or item is None:
        return item
    if isinstance(item, dict):
        return sanitize_props(item, depth=depth + 1)
    if isinstance(item, (list, tuple)):
        if depth >= 3:
            return []
        return [_sanitize_list_item(sub, depth + 1) for sub in item[:15]]
    return sanitize_text(str(item), max_chars=100)


def sanitize_props(props: Optional[dict[str, Any]], depth: int = 0) -> dict[str, Any]:
    """
    Return a copied props dict with sensitive keys removed and string values
    sanitized. Supports nested dictionaries and lists of dicts up to depth 3.
    """
    if not props or not isinstance(props, dict) or depth > 3:
        return {}
    safe: dict[str, Any] = {}
    for key, value in props.items():
        key_l = str(key).lower()
        if key_l == 'page_path':
            safe[key] = sanitize_page_path(str(value)) if value is not None else ''
            continue
        if any(token in key_l for token in _SENSITIVE_KEY_TOKENS):
            continue
        if isinstance(value, str):
            safe[key] = sanitize_text(value, max_chars=500)
        elif isinstance(value, (int, float, bool)) or value is None:
            safe[key] = value
        elif isinstance(value, dict):
            safe[key] = sanitize_props(value, depth=depth + 1)
        elif isinstance(value, (list, tuple)):
            safe[key] = [_sanitize_list_item(item, depth) for item in value[:25]]
        else:
            safe[key] = sanitize_text(str(value), max_chars=200)
    return safe
