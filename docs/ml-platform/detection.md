# Detection Engine

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Detection--Engine-458a7b.svg)](detection_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](detection_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](detection.md) · [🇷🇺 Русская версия](detection_ru.md)

## 📚 Table of Contents

- [Built-in inference providers](#built-in-inference-providers)
- [Loading a model](#loading-a-model)
- [Inference backends](#inference-backends)
- [Unified inference result](#unified-inference-result)
- [ONNX and sidecar manifest](#onnx-and-sidecar-manifest)
- [Model metadata](#model-metadata)
- [Custom adapter contract](#custom-adapter-contract)
- [Custom architecture guide](#custom-architecture-guide)
- [Provider availability](#provider-availability)
- [Related documentation](#related-documentation)

---



Detection Engine provides a unified inference interface for multiple model families. The adapter registry lives in `system/detection/registry.py`; the common contract is defined in `system/detection/interface.py`.

## 📌 Built-in inference providers

| Provider ID | Formats declared by the registry | Main dependencies | Notes |
|---|---|---|---|
| `ultralytics` | `.pt`, `.pth`, `.engine`, `.trt` | PyTorch, Ultralytics; optional TensorRT | Native Ultralytics adapter. Engine files depend on compatible CUDA/TensorRT/GPU versions. |
| `rf_detr` | `.pth`, `.pt`, `.onnx` | PyTorch, RF-DETR | ONNX files use ONNX Runtime. |
| `d_fine` | `.pth`, `.pt`, `.onnx` | PyTorch | Checkpoint compatibility depends on its structure and model variant. |
| `rtmdet` | `.pth`, `.onnx` | PyTorch, MMDetection; optional MMCV | A matching config file is required for PyTorch checkpoints. |
| `onnx` | `.onnx` | ONNX Runtime | Generic adapter for supported YOLO/DETR output contracts and custom models with a sidecar manifest. |

These are formats declared by the registry, not a guarantee that every file with that extension can be loaded. A checkpoint must match its adapter and library version. ONNX models must match the preprocessing, input shape, and output contract.

## 📌 Loading a model

```python
import cv2
from system.detection.registry import load_detector

detector = load_detector(
    "ultralytics",
    "config/ultralytics/models/yolo11n.pt",
    device="cpu",
    confidence=0.4,
)

frame = cv2.imread("sample.jpg")
if frame is None:
    raise RuntimeError("Could not read sample.jpg")

try:
    result = detector.predict(frame)
    print(f"Objects: {len(result)}")
    print(f"Inference: {result.inference_time_ms:.1f} ms")
    for item in result:
        print(item.class_id, item.class_name, item.confidence, item.to_xyxy())
finally:
    detector.unload()
```

For CUDA, pass a supported device value such as `device="cuda:0"`. Having a GPU does not guarantee that the required PyTorch/ONNX Runtime build and adapter dependencies are installed. Check `get_provider_status()` / `get_provider_statuses()` and CVCounter system diagnostics.

## 📌 Inference backends

- **PyTorch CPU/CUDA** — used by native adapters when the required dependencies are installed.
- **ONNX Runtime** — uses available Execution Providers. Pass an ordered `providers` list when loading an ONNX model, for example `["CUDAExecutionProvider", "CPUExecutionProvider"]`.
- **DirectML / OpenVINO** — available only when the corresponding Execution Provider is exposed by the installed ONNX Runtime. Check `onnxruntime.get_available_providers()`; installing the Python package `openvino` alone does not prove that `OpenVINOExecutionProvider` is available.
- **TensorRT** — supported through compatible Ultralytics TensorRT engine files and/or an available ONNX Runtime TensorRT Execution Provider. Engine files are usually tied to TensorRT, CUDA, and GPU versions; portability is not guaranteed.

OpenVINO IR `.xml/.bin` files are not loaded directly by Detection Engine. Use an ONNX model with ONNX Runtime and an available OpenVINO Execution Provider.

## 📌 Unified inference result

Adapters return `DetectionFrameResult`:

- `detections` — detected objects;
- `model_name`, `model_version`, `inference_backend`;
- `inference_time` in seconds and `inference_time_ms` in milliseconds;
- `image_width`, `image_height`, `metadata`;
- `boxes_xyxy`, `confidences`, `classes`;
- `to_tracker_array()` — `[x1, y1, x2, y2, confidence, class_id]` rows;
- `to_legacy()` — a tuple of boxes, confidences, and classes.

`Detection.x1/y1/x2/y2` are pixel coordinates in the original image, not normalized YOLO coordinates in the 0–1 range. `Detection` normalizes corner ordering, but does not automatically clamp coordinates to image bounds. Call `result.clip_to_image()` when clipping is required.

### Filtering methods mutate the result

`filter_by_confidence()`, `filter_by_classes()`, and `clip_to_image()` mutate `result.detections` in place and return the same result object. `filter_by_classes()` accepts class IDs, not class names. Do not reuse the filtered result as the original detection set.

`suppress_duplicates(iou_threshold=0.65)` is an additional in-place filter that removes overlapping boxes of the same class by IoU. It does not replace architecture-level NMS; use it only when extra post-processing is required.

## 📌 ONNX and sidecar manifest

The generic ONNX adapter is not a universal decoder for arbitrary neural-network outputs. Supported `decoder` values are `yolo_outputs`, `detr_outputs`, and `end2end`. For a custom model, place a sidecar file next to the weights named `<weights-stem>.manifest.json`.

For example, `detector.onnx` uses `detector.manifest.json`.

```json
{
  "schema_version": 1,
  "architecture": "custom",
  "task": "object_detection",
  "format": "onnx",
  "runtime": "onnxruntime",
  "preprocessing": {
    "color_order": "RGB",
    "resize": "letterbox",
    "scale": 0.0039215686
  },
  "input_contract": {
    "layout": "NCHW",
    "dtype": "float32"
  },
  "output_contract": {
    "box_format": "auto",
    "box_coordinates": "auto",
    "score_activation": "auto"
  },
  "decoder": "yolo_outputs"
}
```

Required fields and nested objects are validated when the manifest is read. The output contract must match the model's actual outputs; the example is a skeleton, not a universal configuration for every ONNX model.

```python
from system.detection.registry import load_detector

detector = load_detector(
    "onnx",
    "models/detector.onnx",
    device="cpu",
    providers=["CPUExecutionProvider"],
)
```

## 📌 Model metadata

`get_model_metadata()`, `extract_model_classes()`, and `load_model_manifest()` are in `system.detection.metadata`.

```python
from system.detection.metadata import (
    get_model_metadata,
    extract_model_classes,
    load_model_manifest,
)

weights = "models/detector.onnx"
metadata = get_model_metadata(weights)
classes, source = extract_model_classes(weights)
manifest = load_model_manifest(weights)  # Pass the weights path, not the sidecar JSON path.

print(metadata.get("format"))
print(classes, source)
print(manifest.decoder if manifest else "No sidecar manifest")
```

## 📌 Custom adapter contract

`IDetector` requires `unload()` and `is_loaded()`. An adapter must also implement one method from each pair:

- `load_model()` or `load()`;
- `detect()` or `predict()`;
- `model_info()` or `get_model_info()`.

The second method in each pair acts as a compatibility alias. `get_classes()` defaults to the class mapping in `ModelInfo`; `configure()` and `warmup()` are no-op defaults; `cleanup()` calls `unload()`. There is no `close()` method in the contract.

Register an adapter:

```python
from system.detection.registry import register_detector
from my_package.detector import MyDetector

register_detector("my_detector", MyDetector)
```

The factory is called without arguments and must return an `IDetector` instance. Registering an adapter adds inference support only. It does **not** register a training provider or add training/export support to `train.py`; those require a separate implementation in `system/training/registry.py`.

## 🏛️ Custom architecture guide

See the [custom architecture integration guide](custom-architecture.md) for a complete `IDetector` implementation skeleton, registration through `register_detector()`, and adapter testing.

## 📌 Provider availability

```python
from system.detection.registry import get_provider_statuses

for status in get_provider_statuses():
    print(status["id"], status["inference_available"], status["dependencies"])
```

Availability depends on installed modules and a registered adapter. For diagnostics, inspect the provider error and missing dependency list.


---

## 📚 Related documentation

- [Platform overview](../multi_architecture_guide.md)
- [Other language version](detection_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
