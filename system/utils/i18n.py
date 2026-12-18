# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import json
import os
from pathlib import Path
from typing import Any, Mapping

_translations_cache: dict[str, tuple[float, dict]] = {}
_DEFAULT_LANGUAGE = 'ru'


def _get_default_language() -> str:
    """Return configured language, falling back to Russian."""
    try:
        from system.managers.config_manager import config
        if config is not None:
            return config.get('general.default_language', _DEFAULT_LANGUAGE) or _DEFAULT_LANGUAGE
    except (ImportError, AttributeError):
        pass
    return _DEFAULT_LANGUAGE


def _load_translation_file(file_path: Path) -> dict[str, str]:
    """Load a single JSON translation dictionary safely."""
    try:
        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            return {}
        return {
            str(key): str(value)
            for key, value in data.items()
            if isinstance(key, str) and isinstance(value, str)
        }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def load_translations(
    language_code: str,
    extension_dirs: Mapping[str, str | Path] | None = None,
) -> dict:
    """
    Load application translations and merge translations shipped by extensions.

    Core strings use langs/{language_code}.json. Each extension may provide
    langs/{language_code}.json beside its manifest/package. Extension keys are
    namespaced as extension.<extension_id>.<source string> to prevent collisions.
    """
    language_code = str(language_code or _DEFAULT_LANGUAGE)
    file_path = Path("langs") / f"{language_code}.json"

    try:
        core_mtime = file_path.stat().st_mtime
    except OSError:
        core_mtime = 0.0

    extension_files: list[tuple[str, Path, float]] = []
    for extension_id, directory in (extension_dirs or {}).items():
        if not directory:
            continue
        extension_path = Path(directory)
        translation_file = extension_path / f"{language_code}.json"
        try:
            mtime = translation_file.stat().st_mtime
        except OSError:
            continue
        extension_files.append((extension_id, translation_file, mtime))

    cache_key = language_code + "|" + "|".join(
        f"{extension_id}:{path}:{mtime}" for extension_id, path, mtime in extension_files
    )
    cache_mtime = hash((core_mtime, tuple((extension_id, str(path), mtime)
                                          for extension_id, path, mtime in extension_files)))
    cached = _translations_cache.get(cache_key)
    if cached and cached[0] == cache_mtime:
        return cached[1]

    translations = _load_translation_file(file_path)
    for extension_id, translation_file, _ in extension_files:
        extension_translations = _load_translation_file(translation_file)
        for key, value in extension_translations.items():
            namespaced_key = f"extension.{extension_id}.{key}"
            translations.setdefault(namespaced_key, value)

    _translations_cache[cache_key] = (cache_mtime, translations)
    return translations


def trans(text: str, **kwargs: Any) -> str:
    """
    Translate text using application langs/*.json dictionaries.

    Args:
        text: English source string.
        **kwargs: Optional language override and placeholder replacements.
    """
    lang = kwargs.pop('lang', None) or _get_default_language()
    lang_list = load_translations(lang)
    if text in lang_list:
        text = lang_list[text]

    for key, value in kwargs.items():
        text = text.replace('{' + key + '}', str(value))

    return text
