# Integrating a custom architecture into CVCounter

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-ML--Platform-458a7b.svg)](custom-architecture_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](custom-architecture_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](custom-architecture.md) · [🇷🇺 Русская версия](custom-architecture_ru.md)

## 📚 Table of Contents

- [1. Integration architecture](#1-integration-architecture)
- [2. Implementing a custom inference adapter](#2-implementing-a-custom-inference-adapter)
- [3. Implementing a custom training provider](#3-implementing-a-custom-training-provider)
- [4. What a true external plugin API would require](#4-what-a-true-external-plugin-api-would-require)
- [5. Suggested external package layout](#5-suggested-external-package-layout)
- [6. Integration checklist](#6-integration-checklist)
- [See also](#see-also)

---



This guide is for developers who want to connect their own model or ML framework to CVCounter.

The platform has two independent integration points:

- **Inference adapter** — loads a checkpoint and runs detection on frames.
- **Training provider** — prepares inputs, runs training, and returns a checkpoint.

They are connected by the training result, but registered and validated separately. Having one does not imply the other exists.

## 🏛️ 1. Integration architecture

| Component | Contract | Registry | Responsibility |
|---|---|---|---|
| Detection Engine | `IDetector` | `system/detection/registry.py` | Inference |
| Training Engine | `BaseTrainingProvider` | `system/training/registry.py` | Training and export |
| Dataset Engine | YOLO/COCO and internal annotations | `system/datasets/` | Data preparation |

The overall flow is:

1. Dataset Engine prepares images and annotations.
2. A training provider trains the model and returns `TrainingResult`.
3. The checkpoint is tested with a compatible inference adapter.
4. Detection Engine returns a unified `DetectionFrameResult`.
5. CVCounter consumes the result in its frame-processing pipeline.

Do not consider an architecture integration complete until its checkpoint passes an independent inference test.

## 📌 2. Implementing a custom inference adapter

### 2.1. IDetector contract

The interface is defined in `system/detection/interface.py`.

An adapter must implement:

- `unload() -> None`;
- `is_loaded() -> bool`;
- one loading method: `load_model(weights, **kwargs)` or `load(weights, **kwargs)`;
- one inference method: `detect(image, **kwargs)` or `predict(image, **kwargs)`;
- one metadata method: `model_info()` or `get_model_info()`.

The other method in each pair is a compatibility alias. The base class provides defaults for `configure()`, `warmup()`, `get_classes()`, and `cleanup()`.

The `detect()`/`predict()` method receives an image as a NumPy array. In the typical CVCounter pipeline this is an OpenCV BGR frame. The adapter owns preprocessing: resizing, color conversion, normalization, and tensor preparation.

### 2.2. Result format

Inference must return `DetectionFrameResult` from `system/detection/result.py`.

Each object is a `Detection`:

- `class_id` — integer class ID;
- `class_name` — class name;
- `confidence` — confidence score;
- `x1`, `y1`, `x2`, `y2` — bounding-box coordinates in pixels in the original image.

Coordinates must be mapped back to the original frame, not left in resized or letterboxed tensor space. Corner coordinates are absolute pixel values, not normalized 0–1 values.

Example result:

```python
from system.detection.result import Detection, DetectionFrameResult

result = DetectionFrameResult(
    detections=[
        Detection(
            class_id=0,
            class_name="part_ok",
            confidence=0.94,
            x1=120,
            y1=80,
            x2=260,
            y2=220,
        )
    ],
    model_name="MyDetector",
    model_version="1.0.0",
    inference_backend="my-runtime",
    inference_time=0.012,  # seconds
    image_width=1920,
    image_height=1080,
)
```

### 2.3. Minimal adapter skeleton

The following is a structural example. Replace `MyRuntime` and output decoding with your framework's API. It is not a ready-made decoder for arbitrary models.

```python
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from system.detection.interface import IDetector, ModelInfo
from system.detection.result import Detection, DetectionFrameResult


class MyDetector(IDetector):
    def __init__(self) -> None:
        self.model = None
        self.weights_path: str | None = None
        self.device = "cpu"
        self.classes = {0: "part_ok", 1: "part_defect"}

    def load_model(self, weights: str | Path, **kwargs: Any) -> None:
        path = Path(weights)
        if not path.is_file():
            raise FileNotFoundError(path)

        self.device = str(kwargs.get("device", "cpu"))
        self.model = MyRuntime.load(str(path), device=self.device)
        self.weights_path = str(path)

    def detect(self, image: np.ndarray, **kwargs: Any) -> DetectionFrameResult:
        if not self.is_loaded():
            raise RuntimeError("Detector is not loaded")

        height, width = image.shape[:2]
        started = perf_counter()

        # Implement preprocessing, runtime inference, decoding,
        # confidence filtering and coordinate restoration here.
        raw_outputs = self.model.predict(image)
        detections: list[Detection] = []

        for item in raw_outputs:
            class_id = int(item.class_id)
            x1, y1, x2, y2 = item.xyxy
            detections.append(
                Detection(
                    class_id=class_id,
                    class_name=self.classes.get(class_id, str(class_id)),
                    confidence=float(item.confidence),
                    x1=float(x1),
                    y1=float(y1),
                    x2=float(x2),
                    y2=float(y2),
                )
            )

        elapsed = perf_counter() - started
        return DetectionFrameResult(
            detections=detections,
            model_name="MyDetector",
            model_version="1.0.0",
            inference_backend="my-runtime",
            inference_time=elapsed,
            image_width=width,
            image_height=height,
        )

    def model_info(self) -> ModelInfo:
        return ModelInfo(
            architecture="my_detector",
            model_name="MyDetector",
            weights_path=self.weights_path,
            device=self.device,
            active_provider="my-runtime",
            inference_backend="my-runtime",
            num_classes=len(self.classes),
            classes=self.classes,
        )

    def unload(self) -> None:
        if self.model is not None:
            # Release framework/GPU resources using the runtime's API.
            del self.model
            self.model = None

    def is_loaded(self) -> bool:
        return self.model is not None
```

Important considerations:

- Release GPU and runtime resources in `unload()`.
- Restore coordinates after resizing.
- Handle empty results and frames of different dimensions.
- `DetectionFrameResult.filter_by_confidence()`, `filter_by_classes()`, and `clip_to_image()` mutate the result in place.
- Do not run NMS twice if the model/runtime has already applied it correctly.
- Keep class IDs and names consistent with the camera configuration and dataset.

### 2.4. Register the adapter

The `system/detection/registry.py` module exposes:

```python
from system.detection.registry import register_detector
from my_package.detector import MyDetector

register_detector("my_detector", MyDetector)
```

The factory is called without arguments and must return an `IDetector` instance. Pass dependencies through adapter configuration, a zero-argument factory, or your own object-creation mechanism; do not expect the registry to pass constructor arguments.

Registration is local to the current Python process. Calling it from a separate CLI script does not register the adapter in the CVCounter web process.

To integrate it into the application:

1. Install the adapter package in the application's Python environment.
2. Import it and call `register_detector()` from application bootstrap/startup code that runs before detector creation.
3. Set the alias as the camera's `model_type`.
4. Set the checkpoint path in `weights_path`.
5. Verify that registration runs in the same process that owns the camera.

The built-in architecture list and automatic filename/extension detection are not updated by `register_detector()`. Set the explicit custom alias in `model_type`; do not rely on automatic architecture detection.

### 2.5. Test the adapter

Minimal smoke test:

```python
import cv2
from system.detection.registry import register_detector, load_detector
from my_package.detector import MyDetector

register_detector("my_detector", MyDetector)

detector = load_detector(
    architecture="my_detector",
    weights="models/my_detector/model.pth",
    device="cpu",
)

frame = cv2.imread("sample.jpg")
if frame is None:
    raise RuntimeError("Could not read sample.jpg")

try:
    result = detector.predict(frame)
    assert result.image_width == frame.shape[1]
    assert result.image_height == frame.shape[0]
    for detection in result:
        assert 0 <= detection.confidence <= 1
        assert detection.x2 >= detection.x1
        assert detection.y2 >= detection.y1
finally:
    detector.unload()
```

Also test empty results, multiple classes, edge coordinates, different image sizes, repeated load/unload, long-running memory usage, and actual latency on the target hardware.

## 🎓 3. Implementing a custom training provider

### 3.1. BaseTrainingProvider contract

The shared contract lives in `system/training/base.py`.

A provider declares:

- `id` — unique identifier;
- `tasks` — supported tasks;
- `dataset_formats` — accepted dataset formats;
- `export_formats` — supported export formats.

Main methods:

- `prepare(request)` — validate and prepare inputs;
- `train(request) -> TrainingResult` — run training;
- `export(weights, export_format, device)` — optional export;
- `base_models()`, `curated_models()`, `supports_base_model()`, `download_base_model()` — base-checkpoint catalog and download support, when implemented.

`BaseTrainingProvider.prepare()` checks that the task, dataset format, and export format match the provider's declared capabilities. The provider must also validate its own files, libraries, and parameters.

### 3.2. TrainingRequest

The Training Engine passes a `TrainingRequest` object:

| Field | Purpose |
|---|---|
| `config_name` | Configuration/run name |
| `dataset_name` | Dataset name |
| `dataset_root` | Dataset root directory |
| `dataset_format` | Format, such as `yolo` or `coco` |
| `dataset_paths` | Paths to YAML/JSON and other input files |
| `classes` | Tuple of class names |
| `task` | Task, such as `detect` |
| `base_model` | Starting checkpoint or model identifier |
| `epochs`, `img_size`, `batch`, `device` | Main training parameters |
| `provider` | Provider ID |
| `export_format` | Requested export format or `None` |
| `project_root`, `run_dir` | Project and run paths |
| `options` | Provider-specific options |
| `progress_callback` | Progress callback |
| `cancel_check` | Cancellation check function |

Do not assume every field is populated for every launch path. Validate required values in `prepare()`.

### 3.3. TrainingResult

The `train()` method must return `TrainingResult`:

- `weights: Path` — required path to the final checkpoint;
- `run_dir: Path | None` — run directory;
- `exported: Path | None` — exported artifact;
- `metrics: dict` — metrics and additional results.

Return an unambiguous path to a file that actually exists. Do not return a temporary file that is removed when the worker exits.

### 3.4. Provider skeleton

```python
from pathlib import Path

from system.training.base import (
    BaseTrainingProvider,
    TrainingRequest,
    TrainingResult,
)


class MyTrainingProvider(BaseTrainingProvider):
    id = "my_arch"
    tasks = ("detect",)
    dataset_formats = ("coco",)
    export_formats = ()

    def prepare(self, request: TrainingRequest) -> None:
        super().prepare(request)

        train_json = request.dataset_paths.get("train")
        val_json = request.dataset_paths.get("val")
        if not train_json or not Path(train_json).is_file():
            raise FileNotFoundError("COCO train annotations are required")
        if not val_json or not Path(val_json).is_file():
            raise FileNotFoundError("COCO val annotations are required")

        # Validate image paths, class mapping, framework version,
        # checkpoint compatibility, and provider-specific options.

    def train(self, request: TrainingRequest) -> TrainingResult:
        self.prepare(request)

        run_dir = Path(request.run_dir or self.runs_dir(request.project_root))
        run_dir.mkdir(parents=True, exist_ok=True)

        # Initialize your framework and run training here.
        # Check request.cancel_check between safe work units.
        # Send progress dictionaries through request.progress_callback.
        checkpoint = run_dir / "weights" / "best.pth"
        checkpoint.parent.mkdir(parents=True, exist_ok=True)

        # Replace this placeholder with the actual training call.
        # The framework must create the checkpoint before returning.

        if not checkpoint.is_file():
            raise RuntimeError("Training did not produce the expected checkpoint")

        return TrainingResult(
            weights=checkpoint,
            run_dir=run_dir,
            metrics={},
        )
```

This is a contract skeleton, not a complete training implementation. Calling the ML framework, preparing its inputs, and saving the checkpoint are the provider's responsibility.

### 3.5. Progress and cancellation

If the provider supports progress reporting, call:

```python
if request.progress_callback:
    request.progress_callback({
        "event": "epoch",
        "epoch": current_epoch,
        "epochs": request.epochs,
        "metrics": metrics,
    })
```

Keep event payloads consistent with the progress consumer. Do not send large tensors or images through the callback.

Check for cancellation between safe work units:

```python
if request.cancel_check and request.cancel_check():
    from system.training.base import TrainingCancelledError
    raise TrainingCancelledError("Training cancelled")
```

If the underlying framework supports callback-based cancellation, connect it to `cancel_check`. Stopping a Python thread alone does not guarantee safe termination of a GPU job or checkpoint persistence.

### 3.6. Current training registry limitation

**Important current limitation:** unlike Detection Engine, Training Engine does not yet expose a public `register_training_provider()` function or automatic discovery of third-party packages.

`system/training/registry.py` uses a static tuple named `_BUILTIN_TRAINING_PROVIDERS`. The functions `resolve_provider_id()`, `get_provider_definition()`, `load_provider()`, `training_provider_ids()`, and `resolve_training_provider()` only work with entries in that tuple.

Therefore, inheriting from `BaseTrainingProvider` is not sufficient. To integrate a provider into the current core:

1. Add the provider module and class to the project or a maintained fork.
2. Add a `BuiltinTrainingProvider` entry to `_BUILTIN_TRAINING_PROVIDERS`.
3. Set a unique `id`, aliases, module, class name, dependencies, tasks, dataset formats, export formats, and capability flags.
4. Add dependency installation to the project's installer/requirements mechanism.
5. Ensure config, model, and run paths follow the provider conventions.
6. If using `TrainingEngine.start_training()`, extend its `_resolve_provider()`: it currently has explicit branches for built-in architectures and otherwise falls back to the Ultralytics provider.
7. Test the CLI, web TrainingJobManager, run listing, and deployment of the resulting checkpoint.

Do not declare `supports_training=True` until `train()` is implemented and tested.

### 3.7. Capability flags and dependencies

The provider definition includes:

- `supports_training`;
- `supports_finetuning`;
- `supports_export`;
- `supports_validation`;
- `dependencies`;
- `optional_dependencies`;
- `install_provider`.

These values are used to report capabilities and check dependencies. Do not advertise export or validation unless the provider actually implements them.

`dataset_formats` and `tasks` are also used for compatibility checks. Declare only the formats and tasks the provider can really process.

### 3.8. Configuration and artifact paths

The base class provides:

- `directories()`;
- `models_dir()`;
- `runs_dir()`;
- `base_models()`.

Directories are resolved through `resolve_provider_training_paths()`. Use these methods instead of hard-coded paths so the project root and project conventions are respected.

The current registry's run listing and lookup helpers search known checkpoint names under provider/task/run directories. If your provider stores weights elsewhere or uses another filename, update run discovery and related interfaces consistently.

### 3.9. Validate the training-to-inference handoff

Training providers and inference adapters are independent. After training:

1. Verify that `TrainingResult.weights` exists.
2. Identify the checkpoint format and runtime requirements.
3. Implement or select a compatible `IDetector`.
4. Test loading through `load_detector()`.
5. Compare class IDs and names with the dataset.
6. Verify coordinates against the original image.
7. Run a load test and verify resource cleanup.

Do not assume that a checkpoint can be loaded by an adapter just because their provider names look similar. For example, the presence of a TorchVision training provider does not make an arbitrary TorchVision `.pth` checkpoint automatically compatible with another adapter.

## 📌 4. What a true external plugin API would require

If the goal is to let third-party developers install a package and add a provider without changing CVCounter core, the current implementation is not sufficient.

A complete external API would require additional platform work:

- a public training provider registry with `register_training_provider()`;
- discovery of installed plugins (for example, Python entry points);
- one provider resolution path shared by CLI, web TrainingJobManager, and Python API;
- unified capability and availability reporting for external providers;
- dependency configuration and safe import-error handling;
- consistent contracts for catalogs, runs, checkpoints, and metadata;
- tests for registration, compatibility, launch, cancellation, export, and inference handoff.

This is a core platform feature, not documentation alone. Until it is implemented, this guide describes integration into the CVCounter codebase or a maintained fork.

## 📌 5. Suggested external package layout

An inference adapter package could look like:

```text
cvcounter-my-detector/
├── pyproject.toml
├── README.md
└── my_detector/
    ├── __init__.py
    └── detector.py
```

Add a separate training module and contract tests for a training provider. Without external discovery, installing the package alone will not register it with Training Engine; core registration is still required.

## 🧩 6. Integration checklist

### Inference adapter

- [ ] Implements the `IDetector` contract.
- [ ] Returns `DetectionFrameResult` with original-frame coordinates.
- [ ] Releases resources correctly.
- [ ] Is registered through `register_detector()`.
- [ ] Registration import runs inside the CVCounter process.
- [ ] Explicit alias is configured for the camera.
- [ ] CPU/GPU, image sizes, and long-running operation are tested.

### Training provider

- [ ] Implements the `BaseTrainingProvider` contract.
- [ ] Validates inputs and dependencies.
- [ ] Implements progress/cancellation when advertised.
- [ ] Returns an existing checkpoint through `TrainingResult`.
- [ ] Capability flags match actual behavior.
- [ ] Is added to the current core's static registry.
- [ ] CLI and web launch paths are tested.
- [ ] The checkpoint loads through a compatible inference adapter.

## 📌 See also

- [Practical training: from video to inference](practical-training.md)
- [Detection Engine](detection.md)
- [Training Engine](training.md)
- [Dataset Engine](datasets.md)
- [Multi-architecture platform overview](../multi_architecture_guide.md)


---

## 📚 Related documentation

- [Platform overview](../multi_architecture_guide.md)
- [Other language version](custom-architecture_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
