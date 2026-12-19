# Training Engine

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Training--Engine-458a7b.svg)](training_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](training_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](training.md) · [🇷🇺 Русская версия](training_ru.md)

## 📚 Table of Contents

- [Capability matrix](#capability-matrix)
- [Check providers and available datasets](#check-providers-and-available-datasets)
- [Expected input layout](#expected-input-layout)
- [Train from the CLI](#train-from-the-cli)
- [Train through the Python API](#train-through-the-python-api)
- [Fine-tuning and continuing from weights](#fine-tuning-and-continuing-from-weights)
- [Export](#export)
- [Output locations](#output-locations)
- [Troubleshooting](#troubleshooting)

---



The Training Engine is separate from the Detection Engine. A training provider, dataset format, and inference adapter are independent concepts. Built-in training capabilities are declared in `system/training/registry.py`.

## 📌 Capability matrix

| Provider | Tasks | Dataset format | Training / fine-tuning | Built-in export |
|---|---|---|---|---|
| `ultralytics` | detect, segment, classify, pose | YOLO | Yes / yes | ONNX, TensorRT engine |
| `torchvision` | detect | COCO | Yes / yes | No |
| `rf_detr` | detect | COCO, YOLO | Yes / yes | No |
| `d_fine` | detect | COCO, YOLO declared | Not implemented yet | No |
| `rtmdet` | detect | COCO, YOLO declared | Not implemented yet | No |

The presence of `d_fine` and `rtmdet` in the registry means the system knows these provider IDs; it does not mean training is implemented. Check `supports_training`, `supports_finetuning`, `supports_export`, and dependency availability. Generic ONNX is an inference provider, not a training provider.

`torchvision` is a training provider, not a universal Detection Engine adapter for every generated `.pth` checkpoint. Directly loading a TorchVision training checkpoint for inference in CVCounter is not guaranteed.

## 🗂️ Check providers and available datasets

```bash
python train.py providers
python train.py list --provider ultralytics
python train.py list --provider rf_detr
```

The first command reports tasks, dataset formats, export formats, and dependency availability. The `list` command displays YOLO YAML configurations or COCO datasets available to the selected provider.

## 📌 Expected input layout

**YOLO**: the provider looks for a YAML config in the selected provider's config directory. The YAML must include `path`, `train`, `val`, and `names`. Train/val paths are resolved relative to `path` unless they are absolute.

**COCO**: the CLI expects:

```text
storage/datasets/<dataset_name>/
└── coco/
    └── annotations/
        ├── instances_train.json
        └── instances_val.json
```

Images referenced by `images[].file_name` must be available at paths expected by the selected provider. The presence of JSON files alone does not guarantee that image paths are valid.

## 🎓 Train from the CLI

Ultralytics with YOLO:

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

RF-DETR with COCO:

```bash
python train.py train \
  --config custom_dataset \
  --provider rf_detr \
  --dataset-format coco \
  --epochs 50 \
  --batch 8 \
  --device 0
```

`--config` is a config/dataset name, not an arbitrary path to a YAML or JSON file. For COCO, it matches `storage/datasets/<dataset_name>/`. For YOLO, the selected provider's YAML config is used.

Post-training export is available only for providers and formats declared in the compatibility matrix. In the current registry, built-in export is implemented by Ultralytics.

## 🎓 Train through the Python API

`TrainingEngine` runs a job in a background thread and returns a job object. This RF-DETR example expects COCO files under `dataset_root/coco/annotations/`:

```python
from system.training.engine import TrainingEngine

engine = TrainingEngine()
job = engine.start_training(
    architecture="rf_detr",
    dataset_name="custom_dataset",
    dataset_root="storage/datasets/custom_dataset",
    classes=("target_a", "target_b"),
    epochs=50,
    batch_size=8,
    img_size=640,
    learning_rate=1e-4,
    device="cuda:0",
)

print(job.job_id, job.state)
```

Check provider dependencies and dataset compatibility before starting. Only one active job can run in a single `TrainingEngine` instance at a time.

**Current Python API limitation:** `TrainingEngine.start_training()` currently selects the dataset format by architecture name: it chooses COCO only for `rf_detr` and `d_fine`, and YOLO for all others. This shortcut therefore does not match the declared COCO format for `torchvision`. For TorchVision, use a validated `TrainingRequest`/provider path or fix format resolution in TrainingEngine first. Do not infer API support from the registry matrix alone.

## 📌 Fine-tuning and continuing from weights

The `pretrained_weights` parameter supplies a checkpoint as the starting weights for training/fine-tuning:

```python
job = engine.start_training(
    architecture="rf_detr",
    dataset_name="factory_cam",
    dataset_root="storage/datasets/factory_cam",
    classes=("part_ok", "part_defect"),
    pretrained_weights="models/rf_detr/pretrained.pth",
    epochs=25,
    batch_size=8,
    device="cuda:0",
)
```

This is not equivalent to a full training resume. Passing `last.pth` as `pretrained_weights` does not automatically restore optimizer state, scheduler state, or the epoch number. Exact resume requires an explicit implementation in the relevant provider.

## 📦 Export

The CLI exports a completed run through the provider that trained it:

```bash
python train.py export --config <run_name> --provider ultralytics --export onnx
python train.py export --config <run_name> --provider ultralytics --export engine --device 0
```

Check allowed formats with `python train.py providers`. RF-DETR, TorchVision, D-FINE, and RTMDet do not declare built-in export formats in the current registry.

## 📌 Output locations

Output paths depend on the provider and project configuration. Use CLI output and the returned job result rather than assuming one universal folder layout. Before inference, verify that the checkpoint format is supported by a Detection Engine adapter.

## 📌 Troubleshooting

- **Provider unavailable** — inspect missing dependencies in `python train.py providers`.
- **Incompatible dataset format** — check the provider/format matrix above.
- **COCO annotations not found** — verify `storage/datasets/<name>/coco/annotations/instances_{train,val}.json`.
- **Training not implemented** — D-FINE and RTMDet do not currently support training in this Training Engine.
- **Export rejected** — verify that the provider declares the requested export format.
- **CUDA out of memory** — reduce batch size or image size if supported by the provider.


---

## 📚 Related documentation

- [Обзор платформы](../multi_architecture_guide.md)
- [Other language version](training_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
