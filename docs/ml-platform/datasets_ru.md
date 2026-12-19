# Движок датасетов (Dataset Engine)

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Dataset--Engine-458a7b.svg)](datasets.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](datasets.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](datasets_ru.md) · [🇬🇧 English version](datasets.md)

CVCounter работает с датасетами YOLO TXT и COCO JSON. Инструменты проверки, разделения и конвертации находятся в `system/datasets/`.

## 📋 Форматы

### YOLO

Типичная структура:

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

В каждом TXT-файле строки имеют формат `class_id x_center y_center width height`; координаты и размеры нормализованы относительно изображения и обычно находятся в диапазоне 0–1. Файл `data.yaml` описывает `path`, `train`, `val` и `names`.

### COCO

Для CLI Training Engine используется структура:

```text
storage/datasets/<dataset_name>/
└── coco/
    └── annotations/
        ├── instances_train.json
        └── instances_val.json
```

COCO JSON содержит массивы `images`, `annotations` и `categories`. Важно не только наличие JSON, но и корректность путей к файлам изображений из `images[].file_name`.

## ✅ Проверка датасета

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

Для COCO передавайте каталог, содержащий `annotations/`, например `storage/datasets/my_dataset/coco`, либо явно укажите `dataset_format="coco"` для пути, который понимает валидатор.

Валидатор проверяет структуру, изображения и аннотации. Проверка утечек между split основана на эвристике выделения префикса имени файла. Это не анализ содержимого видео и не гарантированное определение принадлежности кадров к одной записи; используйте согласованные имена файлов и проверяйте предупреждения вручную.

## ✂️ Разделение по последовательностям

`DatasetSplitter.split_items()` группирует имена файлов по эвристически извлечённому sequence ID и возвращает списки train/val/test. Метод не копирует и не перемещает файлы и не переписывает аннотации.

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

Проверьте получившееся распределение: при малом числе sequence-групп или нестандартном именовании пропорции могут заметно отличаться от заданных.

## 📋 Конвертация форматов

YOLO в COCO:

```python
from system.datasets import DatasetConverter

DatasetConverter.yolo_to_coco(
    yolo_root="storage/datasets/source_yolo",
    output_dir="storage/datasets/converted/coco",
    classes=["person", "car"],
    copy_images=True,
)
```

COCO в YOLO:

```python
DatasetConverter.coco_to_yolo(
    coco_json_path="storage/datasets/source/coco/annotations/instances_train.json",
    images_dir="storage/datasets/source/images/train",
    output_dir="storage/datasets/converted_yolo",
    split="train",
    copy_images=True,
)
```

Конвертер не изменяет исходный датасет. Для `yolo_to_coco` JSON-файлы создаются в `output_dir/annotations/`, а при `copy_images=True` изображения копируются в `output_dir/images/<split>/`. В COCO `file_name` записывается basename изображения. Перед обучением проверьте, что пути из JSON соответствуют фактическому расположению файлов и ожиданиям training provider.

Конвертация аннотаций не заменяет проверку датасета: после преобразования запустите `DatasetValidator` и проверьте изображения, категории, bbox и split.

## 🔐 Защита от data leakage

Кадры одной видеозаписи не должны случайно попасть одновременно в train и val: модель может запомнить фон и особенности камеры вместо обобщаемых признаков. Если имена файлов содержат общий префикс записи, используйте `DatasetSplitter` до формирования split. Для сложных наборов данных задавайте sequence ID из собственного источника метаданных и проверяйте разделение вручную.


---

## 📚 Дополнительная документация

- [Обзор платформы](../multi_architecture_guide_ru.md)
- [Версия на другом языке](datasets.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
