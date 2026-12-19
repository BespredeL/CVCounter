# Practical model training: from video to inference

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Practical--Training-458a7b.svg)](practical-training_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](practical-training_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](practical-training.md) · [🇷🇺 Русская версия](practical-training_ru.md)

## 📚 Table of Contents

- [1. Prepare the environment and define the task](#1-prepare-the-environment-and-define-the-task)
- [2. Create a dataset](#2-create-a-dataset)
- [3. Collect images](#3-collect-images)
- [4. Annotate the images](#4-annotate-the-images)
- [5. Split the data into train and val](#5-split-the-data-into-train-and-val)
- [6. Validate the dataset before training](#6-validate-the-dataset-before-training)
- [7. Export the dataset](#7-export-the-dataset)
- [8. Start training](#8-start-training)
- [9. Evaluate the result](#9-evaluate-the-result)
- [10. Test the model with Detection Engine](#10-test-the-model-with-detection-engine)
- [11. Assign the weights to a CVCounter camera](#11-assign-the-weights-to-a-cvcounter-camera)
- [12. Production checklist](#12-production-checklist)
- [See also](#see-also)
- [Related documentation](#related-documentation)

---



This guide walks through training an object detector on your own data and using the resulting model in CVCounter.

The example uses two detection classes: `part_ok` and `part_defect`. Replace the names, number of classes, architecture, and training parameters with those required by your project.

## ⚙️ 1. Prepare the environment and define the task

Before collecting data, define:

- which objects must be detected;
- which classes must be distinguished;
- what counts as one object;
- what qualifies as a defect;
- the cameras, distances, viewpoints, and lighting in the target environment.

Avoid classes with no consistent visual distinction. If annotators cannot reliably tell two classes apart, the model will struggle too.

Check the Training Engine:

```bash
python train.py providers
```

This command lists built-in providers, supported tasks and dataset formats, export formats, and dependency availability. For a first YOLO experiment, use `ultralytics`.

## 🗂️ 2. Create a dataset

In the CVCounter web interface, open Datasets and create a dataset:

- name: `factory-parts`;
- task: `detect`;
- classes: `part_ok`, `part_defect`.

The project stores it under:

```text
storage/datasets/factory-parts/
├── images/
│   ├── inbox/
│   ├── train/
│   └── val/
├── labels/
│   ├── inbox/
│   ├── train/
│   └── val/
├── annotations/
└── meta.json
```

`inbox` is a staging area for new images. The annotations are exported to the format required by the selected training provider.

## 🗂️ 3. Collect images

There are several ways to add images.

### Option A. Import frames from a recording

If a video is already stored under `storage/saved_recordings`, import it through the dataset interface. Configure:

- the frame sampling step (`every_n`);
- the maximum number of frames;
- the target split, usually `inbox`.

The API endpoint is:

```text
POST /datasets/api/<dataset>/import/recording
```

Example request body:

```json
{
  "path": "storage/saved_recordings/camera-1/shift.mp4",
  "every_n": 10,
  "max_frames": 500,
  "split": "inbox"
}
```

The path must refer to a recording accessible to the project. The server restricts imports to allowed directories.

### Option B. Capture from a running camera

CVCounter can periodically save frames from a running camera directly into a dataset. In the interface, select a camera, capture interval, and frame limit. The API endpoint is:

```text
POST /datasets/api/<dataset>/interval-camera
```

Example start request:

```json
{
  "location": "Camera 1",
  "action": "start",
  "interval": 2,
  "max_frames": 100,
  "split": "inbox"
}
```

The camera must already be configured in CVCounter. Send `"action": "stop"` to stop interval capture.

### Option C. Upload images

You can upload individual images or a ZIP archive through the dataset interface. Previously captured frames can also be imported from `storage/saved_images`.

### Collection guidelines

- Capture different lighting conditions, backgrounds, object positions, motion speeds, and camera distances.
- Include difficult examples: partial occlusion, glare, blur, rare defects, and empty scenes.
- Avoid hundreds of nearly identical adjacent frames. They increase dataset size without adding much diversity.
- Keep private or irrelevant information out of the training set.
- Preserve the source recording, camera, or shift identity. You will need it when splitting the dataset.

The number of images alone does not determine dataset quality. Diversity and annotation consistency are usually more important than simply collecting more frames.

## 🗂️ 4. Annotate the images

Open the dataset images in the CVCounter annotation editor. For object detection, draw bounding boxes and assign each object one of the dataset classes.

Guidelines:

1. Enclose the whole visible object without including unnecessary background.
2. Apply the same rules across all images.
3. Do not annotate visually identical cases inconsistently.
4. Decide in advance how to annotate partially occluded objects: visible area only, or the full estimated object extent.
5. Keep images without target objects when they represent realistic operating conditions. These can be useful negative samples.
6. Review rare classes separately; they are often underrepresented.

CVCounter stores the original annotations as JSON files under `annotations/`. This is the project's internal representation. It is exported to YOLO or COCO before training.

## 🎓 5. Split the data into train and val

The model must be validated on images that were not used to update its weights.

A common starting point is:

- train — about 80%;
- val — about 20%.

These are guidelines, not fixed requirements. Adjust the split for small or imbalanced datasets.

**Video-specific warning:** do not randomly distribute adjacent frames from the same recording across train and val. The model may see almost identical backgrounds and objects in both sets, making validation metrics overly optimistic.

Prefer splitting by source video, camera, shift, or time period. Keep each complete recording in one split. Use `inbox` as a staging area, then move images to `train` or `val` in the dataset interface.

The project includes `DatasetSplitter.split_items()`, which groups filenames using a heuristically extracted sequence identifier. It returns train/val/test lists, but **does not move files or update annotations**. Its grouping depends on filename patterns, so review the result manually.

The DatasetService automatic split method randomly distributes images and is not sequence-aware. Do not use it without review when your data comes from video.

It is useful to keep a separate test set untouched until final evaluation. CVCounter's built-in training export creates train and val; organize and evaluate a test set separately when needed.

**One more important export behavior:** if the `val` split is empty, the current `DatasetService.export_for_training()` automatically copies one training image into `val` (and its YOLO label when present). This is a technical fallback, not a valid independent validation set. Do not treat metrics from this split as a reliable quality estimate. Prepare a separate validation set from different recordings and inspect its contents before training.

## 🗂️ 6. Validate the dataset before training

Check the dataset structure, images, and annotations:

```python
from system.datasets import DatasetValidator

validator = DatasetValidator(check_images_loadable=True)
report = validator.validate(
    "storage/datasets/factory-parts",
    dataset_format="yolo",
)

print("Valid:", report.is_valid)
print("Images:", report.total_images)
print("Annotations:", report.total_annotations)
print("Errors:", report.error_count)
print("Warnings:", report.warning_count)
print("Leakage detected:", report.leakage_detected)

for issue in report.issues:
    print(issue.severity, issue.category, issue.message)
```

YOLO validation expects exported labels and the corresponding structure. Before export, review the source dataset in the interface and check the DatasetService layout, or export first.

Do not rely only on validator output. Also review:

- missing objects;
- class names and class indices;
- inconsistent class assignments;
- excessive empty or duplicate frames;
- rare situations;
- frames from the same recording assigned to different splits.

The DatasetValidator leakage check uses a filename-prefix heuristic. It does not inspect video content and cannot guarantee that all related frames are detected.

## 🗂️ 7. Export the dataset

CVCounter can export its internal annotations to YOLO or COCO.

Using the Python API:

```python
from system.datasets import DatasetService

service = DatasetService()
result = service.export_for_training(
    "factory-parts",
    dataset_format="yolo",
)
print(result)
```

For YOLO, the export creates:

- `labels/train/*.txt`;
- `labels/val/*.txt`;
- a dataset YAML configuration in the training configuration directory.

Typical YOLO layout:

```text
factory-parts/
├── images/
│   ├── train/
│   └── val/
└── labels/
    ├── train/
    └── val/
```

A YOLO detection label line has this format:

```text
class_id x_center y_center width height
```

Coordinates are normalized relative to image width and height and are normally between 0 and 1.

For COCO:

```python
result = service.export_for_training(
    "factory-parts",
    dataset_format="coco",
)
```

The output is written to:

```text
storage/datasets/factory-parts/coco/annotations/
├── instances_train.json
└── instances_val.json
```

The current COCO exporter supports `detect` and `segment` tasks. For other tasks, use a compatible format and provider.

Before training, make sure that images referenced by COCO `file_name` or the YOLO YAML are available at the paths expected by the provider.

## 🎓 8. Start training

### Ultralytics / YOLO

Check availability first:

```bash
python train.py providers
python train.py list --provider ultralytics
```

Start training:

```bash
python train.py train \
  --config factory-parts \
  --provider ultralytics \
  --dataset-format yolo \
  --task detect \
  --epochs 100 \
  --imgsz 640 \
  --batch 8 \
  --device 0
```

`--config` is the YAML configuration name without its extension, not an arbitrary YAML path. The configuration must be in the directory used by the selected provider.

To export to ONNX after training:

```bash
python train.py train \
  --config factory-parts \
  --provider ultralytics \
  --dataset-format yolo \
  --task detect \
  --epochs 100 \
  --imgsz 640 \
  --batch 8 \
  --device 0 \
  --export onnx
```

The built-in Ultralytics provider declares `onnx` and `engine` export formats. TensorRT engine export depends on a compatible environment and hardware.

### RF-DETR / COCO

If you use RF-DETR, export the dataset as COCO and run:

```bash
python train.py train \
  --config factory-parts \
  --provider rf_detr \
  --dataset-format coco \
  --task detect \
  --epochs 50 \
  --batch 8 \
  --device 0
```

Check actual dependency availability with `python train.py providers`. See [Training Engine](training.md) for the provider capability matrix and supported formats.

### Training parameters

- `--epochs` — number of epochs;
- `--imgsz` — input image size;
- `--batch` — batch size;
- `--device` — `0`, `cpu`, or `auto`;
- `--base-model` — starting checkpoint, when explicitly required;
- `--export` — export format, if supported by the provider.

Start with a moderate batch size and image size. If GPU memory runs out, reduce the batch first, then the image size. Do not assume that more epochs are always better: monitor validation quality and overfitting.

## ✅ 9. Evaluate the result

Record:

- the checkpoint selected for deployment;
- validation metrics;
- per-class quality;
- false-positive and false-negative examples;
- inference speed on the target server;
- quality on video that was not used for training.

Do not evaluate only an aggregate metric. A high overall score can hide poor detection of a rare class such as `part_defect`.

Test on independent recordings and a real camera stream. Look for duplicate detections, missed objects, unstable boxes, and quality changes under different lighting.

A training provider returns its checkpoint path through `TrainingResult.weights`. Run directory layout and additional metrics depend on the provider and ML framework. Do not assume every architecture saves weights in the same format.

## 🎯 10. Test the model with Detection Engine

Before assigning the model to a camera, test it on a separate image:

```python
import cv2
from system.detection.registry import load_detector

detector = load_detector(
    architecture="ultralytics",
    weights="PATH/TO/best.pt",
    device="cpu",
    confidence=0.4,
)

frame = cv2.imread("validation-frame.jpg")
if frame is None:
    raise RuntimeError("Could not read validation-frame.jpg")

try:
    result = detector.predict(frame)
    print("Objects:", len(result))
    print("Inference:", result.inference_time_ms, "ms")

    for item in result:
        print(
            item.class_id,
            item.class_name,
            item.confidence,
            item.to_xyxy(),
        )
finally:
    detector.unload()
```

For ONNX, use `architecture="onnx"` and the ONNX file path. Ensure preprocessing and the decoder match the model's actual input and output. A custom ONNX model may require a sidecar manifest; see [Detection Engine](detection.md).

A file extension such as `.pt`, `.pth`, or `.onnx` does not guarantee compatibility with every adapter. The checkpoint must match the selected architecture and runtime.

## 📌 11. Assign the weights to a CVCounter camera

In the dataset interface, open the trained run and use the action to apply its weights to the required location/camera, if that action is available for the selected model.

The API endpoint is:

```text
POST /datasets/api/training/apply-weights
```

Example:

```json
{
  "location": "Camera 1",
  "weights": "config/ultralytics/runs/detect/factory-parts/weights/best.pt",
  "classes": ["part_ok", "part_defect"]
}
```

The path must point to an existing file. The endpoint stores `weights_path`, infers `model_type` from the path/name, and refreshes the application context. It recommends restarting the application.

**For custom architectures:** automatic architecture detection from a filename or extension may select the wrong adapter. Explicitly set your custom `model_type` in the camera configuration and make sure your adapter registration code is imported in the CVCounter process before the detector is created. Calling `register_detector()` in a separate script does not register an adapter in another process.

After assigning the model, test the camera on a known scene and adjust confidence/IoU thresholds and counting zones. Do not reuse thresholds from another model without validation.

## 🚀 12. Production checklist

- [ ] Class definitions are unambiguous.
- [ ] Different operating conditions and difficult cases are represented.
- [ ] Annotations have been manually reviewed.
- [ ] Train and val are split by independent sources/recordings.
- [ ] There are no obvious duplicates or split leakage.
- [ ] The dataset is exported to a format supported by the provider.
- [ ] Training completed successfully.
- [ ] The model was tested on independent video.
- [ ] Inference speed was measured on the target server.
- [ ] The selected adapter supports the checkpoint.
- [ ] The model was tested on a real camera stream.

## 📌 See also

- [Dataset Engine](datasets.md)
- [Training Engine](training.md)
- [Detection Engine](detection.md)
- [Custom architecture integration guide](custom-architecture.md)
- [Multi-architecture platform overview](../multi_architecture_guide.md)


---

## 📚 Related documentation

- [Обзор платформы](../multi_architecture_guide.md)
- [Other language version](practical-training_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
