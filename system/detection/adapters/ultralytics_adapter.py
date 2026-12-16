# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Legacy alias module. Use system.detection.adapters.yolo_adapter instead."""

from system.detection.adapters.yolo_adapter import UltralyticsYOLOAdapter, YOLOAdapter

__all__ = ["UltralyticsYOLOAdapter", "YOLOAdapter"]
