# Движок обучения (Training Engine)

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Training--Engine-458a7b.svg)](training.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](training.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](training_ru.md) · [🇬🇧 English version](training.md)

## 📚 Содержание

- [Матрица возможностей](#матрица-возможностей)
- [Проверка провайдеров и доступных датасетов](#проверка-провайдеров-и-доступных-датасетов)
- [Ожидаемая структура входных данных](#ожидаемая-структура-входных-данных)
- [Обучение через CLI](#обучение-через-cli)
- [Обучение через Python API](#обучение-через-python-api)
- [Fine-tuning и продолжение работы](#fine-tuning-и-продолжение-работы)
- [Экспорт](#экспорт)
- [Где искать результаты](#где-искать-результаты)
- [Диагностика](#диагностика)

---



Training Engine отделён от Detection Engine. Провайдер обучения, формат датасета и inference adapter — независимые понятия. Список провайдеров и их реальные возможности объявлены в `system/training/registry.py`.

## 📌 Матрица возможностей

| Provider | Задачи | Формат датасета | Обучение / fine-tuning | Встроенный экспорт |
|---|---|---|---|---|
| `ultralytics` | detect, segment, classify, pose | YOLO | Да / да | ONNX, TensorRT engine |
| `torchvision` | detect | COCO | Да / да | Нет |
| `rf_detr` | detect | COCO, YOLO | Да / да | Нет |
| `d_fine` | detect | COCO, YOLO заявлены | Пока нет | Нет |
| `rtmdet` | detect | COCO, YOLO заявлены | Пока нет | Нет |

Наличие `d_fine` и `rtmdet` в реестре означает, что провайдеры известны системе, но не означает, что их обучение реализовано. Проверяйте `supports_training`, `supports_finetuning`, `supports_export` и статус зависимостей. Generic ONNX — inference provider, не training provider.

`torchvision` — провайдер обучения, а не зарегистрированный в Detection Engine универсальный адаптер для загрузки любого полученного `.pth`. Возможность сразу использовать его checkpoint для инференса в CVCounter не гарантируется.

## 🗂️ Проверка провайдеров и доступных датасетов

```bash
python train.py providers
python train.py list --provider ultralytics
python train.py list --provider rf_detr
```

Первая команда показывает задачи, форматы датасетов, форматы экспорта и доступность зависимостей. Команды `list` показывают YOLO YAML-конфиги или COCO-датасеты, доступные выбранному provider.

## 📌 Ожидаемая структура входных данных

**YOLO**: provider ищет YAML-конфиг в каталоге конфигураций выбранного провайдера. YAML должен содержать `path`, `train`, `val` и `names`. Пути train/val разрешаются относительно `path`, если не являются абсолютными.

**COCO**: CLI ожидает:

```text
storage/datasets/<dataset_name>/
└── coco/
    └── annotations/
        ├── instances_train.json
        └── instances_val.json
```

Изображения, на которые ссылаются поля `file_name`, должны быть доступны по путям, ожидаемым конкретным provider. Само наличие JSON-файлов не гарантирует корректность путей к изображениям.

## 🎓 Обучение через CLI

Ultralytics на YOLO:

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

RF-DETR на COCO:

```bash
python train.py train \
  --config custom_dataset \
  --provider rf_detr \
  --dataset-format coco \
  --epochs 50 \
  --batch 8 \
  --device 0
```

`--config` — имя конфига/датасета, а не произвольный путь к YAML или JSON. Для COCO имя соответствует каталогу `storage/datasets/<dataset_name>/`. Для YOLO используется YAML выбранного provider.

Экспорт после обучения поддерживается только теми провайдерами и форматами, которые объявлены в матрице совместимости. В текущем реестре встроенный экспорт реализован у Ultralytics.

## 🎓 Обучение через Python API

`TrainingEngine` запускает задачу в фоновом потоке и возвращает объект задания. Пример для RF-DETR (ожидается COCO-структура внутри `dataset_root/coco/annotations/`):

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

Перед запуском проверьте наличие зависимостей и совместимость provider с форматом датасета. Одновременно в одном экземпляре `TrainingEngine` может выполняться только одна активная задача.

**Ограничение текущего Python API:** `TrainingEngine.start_training()` сейчас выбирает формат датасета по имени архитектуры: COCO задаётся только для `rf_detr` и `d_fine`, для остальных — YOLO. Поэтому этот shortcut не соответствует объявленному формату `torchvision` (COCO). Для TorchVision используйте проверенный путь через `TrainingRequest` и provider либо сначала исправьте определение формата в TrainingEngine. Не делайте вывод о поддержке API только по матрице реестра.

## 📌 Fine-tuning и продолжение работы

Параметр `pretrained_weights` передаёт checkpoint как начальные веса для обучения/fine-tuning:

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

Это не эквивалентно полному resume обучения. Передача `last.pth` как `pretrained_weights` не означает автоматическое восстановление состояния optimizer, scheduler и номера эпохи. Отдельный механизм точного resume должен быть явно реализован соответствующим provider.

## 📦 Экспорт

CLI экспортирует завершённый run через provider, который его обучал:

```bash
python train.py export --config <run_name> --provider ultralytics --export onnx
python train.py export --config <run_name> --provider ultralytics --export engine --device 0
```

Уточняйте допустимые форматы через `python train.py providers`. RF-DETR, TorchVision, D-FINE и RTMDet в текущем реестре не объявляют встроенные форматы экспорта.

## 📌 Где искать результаты

Пути выходных файлов зависят от provider и конфигурации проекта. Используйте сообщения CLI и объект результата задания, а не предполагайте универсальную структуру каталогов для всех архитектур. Для дальнейшего инференса проверьте, что формат checkpoint поддерживается соответствующим адаптером Detection Engine.

## 🔎 Диагностика

- **Provider unavailable** — проверьте отсутствующие зависимости в `python train.py providers`.
- **Incompatible dataset format** — сопоставьте provider и формат с матрицей выше.
- **COCO annotations not found** — проверьте `storage/datasets/<name>/coco/annotations/instances_{train,val}.json`.
- **Training not implemented** — D-FINE и RTMDet пока не поддерживают обучение в текущем Training Engine.
- **Export rejected** — проверьте, что provider объявляет нужный формат экспорта.
- **CUDA out of memory** — уменьшите batch size или image size, если provider позволяет.


---

## 📚 Дополнительная документация

- [Обзор платформы](../multi_architecture_guide_ru.md)
- [Версия на другом языке](training.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
