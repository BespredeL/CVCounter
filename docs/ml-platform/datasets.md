# Dataset Engine

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Dataset--Engine-458a7b.svg)](datasets_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](datasets_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](datasets.md) · [🇷🇺 Русская версия](datasets_ru.md)

CVCounter supports YOLO TXT and COCO JSON datasets. Validation, sequence splitting, and conversion utilities live in `system/datasets/`.

## 📌 Formats

### YOLO

Typical layout:

```text
dataset/
├── data.yaml
├── images/
│   ├── train/
│   └── val/
└── labels/
    ├── train/
    └── val/
```

Each TXT line uses `class_id x_center y_center width height`; coordinates and dimensions are normalized relative to the image and are normally in the 0–1 range. The `data.yaml` file describes `path`, `train`, `val`, and `names`.

### COCO

The Training Engine CLI expects:

```text
storage/datasets/<dataset_name>/
└── coco/
    └── annotations/
        ├── instances_train.json
        └── instances_val.json
```

COCO JSON contains `images`, `annotations`, and `categories` arrays. The paths in `images[].file_name` must resolve to actual image files.

## 🗂️ Validate a dataset

```python
from system.datasets import DatasetValidator

validator = DatasetValidator(check_images_loadable=True)
report = validator.validate("storage/datasets/traffic_data", dataset_format="yolo")

print(report.is_valid)
print(report.total_images, report.total_annotations)
print(report.error_count, report.warning_count)
print(report.leakage_detected)
for issue in report.issues:
    print(issue.severity, issue.category, issue.message)
```

For COCO, pass the directory containing `annotations/`, for example `storage/datasets/my_dataset/coco`, or explicitly specify `dataset_format="coco"` for a path understood by the validator.

The validator checks structure, images, and annotations. Its cross-split leakage check uses a filename-prefix heuristic. It does not inspect video content or guarantee that frames from the same recording are identified; use consistent filenames and review warnings manually.

## 📌 Split by sequence

`DatasetSplitter.split_items()` groups filenames using a heuristically extracted sequence ID and returns train/val/test lists. It does not copy or move files and does not rewrite annotations.

```python
from pathlib import Path
from system.datasets import DatasetSplitter

images = [p.name for p in Path("dataset/images").glob("*.jpg")]
splits = DatasetSplitter.split_items(
    images,
    train_ratio=0.8,
    val_ratio=0.15,
    test_ratio=0.05,
    seed=42,
)
print({name: len(items) for name, items in splits.items()})
```

Review the resulting distribution. With few sequence groups or unusual filename patterns, the actual proportions may differ significantly from the requested ratios.

## 📌 Convert formats

YOLO to COCO:

```python
from system.datasets import DatasetConverter

DatasetConverter.yolo_to_coco(
    yolo_root="storage/datasets/source_yolo",
    output_dir="storage/datasets/converted/coco",
    classes=["person", "car"],
    copy_images=True,
)
```

COCO to YOLO:

```python
DatasetConverter.coco_to_yolo(
    coco_json_path="storage/datasets/source/coco/annotations/instances_train.json",
    images_dir="storage/datasets/source/images/train",
    output_dir="storage/datasets/converted_yolo",
    split="train",
    copy_images=True,
)
```

The converter leaves the source dataset unchanged. For `yolo_to_coco`, JSON files are written to `output_dir/annotations/`; with `copy_images=True`, images are copied to `output_dir/images/<split>/`. The COCO `file_name` field stores only the image basename. Before training, verify that the JSON paths resolve to the actual image locations expected by the selected provider.

Conversion does not replace validation. Run `DatasetValidator` after conversion and check images, categories, bounding boxes, and split assignments.

## 📌 Prevent data leakage

Frames from the same recording should not be randomly distributed across both train and validation sets: the model may learn background and camera-specific details instead of generalizable features. If filenames share a recording prefix, use `DatasetSplitter` before creating splits. For complex datasets, derive sequence IDs from your own metadata and review the split manually.


---

## 📚 Related documentation

- [Platform overview](../multi_architecture_guide.md)
- [Other language version](datasets_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
