# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

from flask import Blueprint

settings_bp = Blueprint('settings', __name__)

from . import api_keys, cameras, extensions, logs, models, onboarding, pages, runtimes, server, telemetry, zone_editor

__all__ = ['settings_bp']
