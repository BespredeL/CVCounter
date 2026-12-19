# CVCounter Multi-Architecture Platform

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Multi--Architecture-458a7b.svg)](multi_architecture_guide_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](multi_architecture_guide_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇬🇧 English version](multi_architecture_guide.md) · [🇷🇺 Русская версия](multi_architecture_guide_ru.md)

## 📚 Table of Contents

- [1. Three independent components](#1-three-independent-components)
- [2. Quick start: inference](#2-quick-start-inference)
- [3. Quick start: training](#3-quick-start-training)
- [4. Practical guides](#4-practical-guides)
- [5. Choosing an architecture and backend](#5-choosing-an-architecture-and-backend)
- [6. Component documentation](#6-component-documentation)
- [7. Hardware acceleration and dependencies](#7-hardware-acceleration-and-dependencies)
- [8. Source code and troubleshooting](#8-source-code-and-troubleshooting)

---



CVCounter uses separate components for inference, training, and dataset operations. This allows different model families and runtime backends to be integrated without coupling the application to a single ML library.

This is the getting-started page: it explains the overall design and provides a short path to run inference or training. Detailed contracts and limitations live in dedicated references.

## 🧠 1. Three independent components

| Component | Responsibility | Source |
|---|---|---|
| Detection Engine | Load models and run inference on frames | `system/detection/` |
| Training Engine | Train and fine-tune models through training providers | `system/training/` |
| Dataset Engine | Validate, split, and convert datasets | `system/datasets/` |

Important: an inference adapter does not imply that training or export is available for that architecture. Each engine has its own registry and capability matrix.

## 🚀 2. Quick start: inference

Example using an Ultralytics model:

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
    raise RuntimeError("Could not read the image")

try:
    result = detector.predict(frame)
    for detection in result:
        print(
            detection.class_name,
            detection.confidence,
            detection.to_xyxy(),
        )
finally:
    detector.unload()
```

The weights path must exist, and dependencies for the selected adapter must be installed. For CUDA, pass a value such as `device="cuda:0"` when a compatible PyTorch/ONNX Runtime build is installed.

## 🚀 3. Quick start: training

Check available providers first:

```bash
python train.py providers
python train.py list --provider ultralytics
```

Example: train Ultralytics on a YOLO dataset:

```bash
python train.py train \
  --config road-map \
  --provider ultralytics \
  --dataset-format yolo \
  --epochs 100 \
  --imgsz 640 \
  --batch 8 \
  --device 0 \
  --export onnx
```

`--config` is the YAML config name in the provider's configuration directory, not an arbitrary file path. For COCO, the CLI expects train and val annotation files under `storage/datasets/<dataset_name>/coco/annotations/`.

## 🧪 4. Practical guides

| Task | Guide |
|---|---|
| Follow the complete workflow from your own video to a working model | [Practical training: from video to inference](ml-platform/practical-training.md) |
| Implement a custom inference adapter or training provider | [Custom architecture integration](ml-platform/custom-architecture.md) |

Inference adapters can be registered through register_detector(). Training providers are currently declared in a static registry; third-party registration without changing core is not supported yet.

## 🏛️ 5. Choosing an architecture and backend

- Choose an architecture based on the model family and checkpoint format.
- Choose a backend based on installed libraries and available hardware.
- Check actual dependency status in CVCounter: having a GPU does not mean the required runtime is available.
- For custom ONNX models, define preprocessing, input/output contracts, and decoder in a sidecar manifest.
- Do not confuse ONNX Runtime Execution Providers (CUDA, OpenVINO, DirectML, TensorRT) with model architectures.

Detailed format, compatibility, and limitation tables are available in the references below.

## 🧠 6. Component documentation

| Task | Guide |
|---|---|
| Choose an architecture, load a model, understand DetectionResult, implement an adapter, or configure ONNX | [Detection Engine](ml-platform/detection.md) |
| Inspect training providers, prepare inputs, train, fine-tune, and export | [Training Engine](ml-platform/training.md) |
| Prepare YOLO/COCO, validate quality, split sequences, and convert datasets | [Dataset Engine](ml-platform/datasets.md) |

## ⚙️ 7. Hardware acceleration and dependencies

The project supports PyTorch CPU/CUDA, ONNX Runtime, and optional runtime packages for acceleration. The available combination depends on the OS, GPU, drivers, and installed provider.

Install dependencies into the same Python environment used by CVCounter. For optional runtimes, use the relevant requirements files and/or the AI Runtimes section in System Information. Some installations require an application restart.

Installing a package does not guarantee that an execution provider is available. Check the actual list with `onnxruntime.get_available_providers()` and the application's diagnostics.

## 🔎 8. Source code and troubleshooting

- Inference adapter registry: `system/detection/registry.py`
- Detector contract: `system/detection/interface.py`
- Result format: `system/detection/result.py`
- Training provider registry: `system/training/registry.py`
- Training CLI: `train.py`
- Dataset validation and conversion: `system/datasets/`

Start troubleshooting by checking provider availability, missing dependencies, weight format, and dataset compatibility with the selected training provider.

---

[Русская документация](multi_architecture_guide_ru.md) · [Detection Engine](ml-platform/detection.md) · [Training Engine](ml-platform/training.md) · [Dataset Engine](ml-platform/datasets.md)


---

## 📚 Related documentation

- [Detection Engine](ml-platform/detection.md), [Training Engine](ml-platform/training.md), and [Dataset Engine](ml-platform/datasets.md)
- [Other language version](multi_architecture_guide_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
