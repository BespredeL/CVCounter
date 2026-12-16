# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Inference backends for neural network execution."""

from system.detection.backends.onnx import ONNXSession

__all__ = ["ONNXSession"]
