# Движок детекции (Detection Engine)

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Detection--Engine-458a7b.svg)](detection_ru.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](detection.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](detection_ru.md) · [🇬🇧 English version](detection.md)

## 📚 Содержание

- [Поддерживаемые inference providers](#поддерживаемые-inference-providers)
- [Загрузка модели](#загрузка-модели)
- [Аппаратные backends](#аппаратные-backends)
- [Общий результат инференса](#общий-результат-инференса)
- [ONNX и sidecar manifest](#onnx-и-sidecar-manifest)
- [Метаданные модели](#метаданные-модели)
- [Контракт собственного адаптера](#контракт-собственного-адаптера)
- [Руководство по собственной архитектуре](#руководство-по-собственной-архитектуре)
- [Проверка доступности](#проверка-доступности)
- [Дополнительная документация](#дополнительная-документация)

---



Detection Engine предоставляет единый интерфейс инференса для разных архитектур. Реестр адаптеров находится в `system/detection/registry.py`, общий контракт — в `system/detection/interface.py`.

## 🔌 Поддерживаемые inference providers

| Provider ID | Форматы, заявленные реестром | Основные зависимости | Примечания |
|---|---|---|---|
| `ultralytics` | `.pt`, `.pth`, `.engine`, `.trt` | PyTorch, Ultralytics; TensorRT опционально | Нативный адаптер Ultralytics. Engine-файлы зависят от совместимости CUDA/TensorRT/GPU. |
| `rf_detr` | `.pth`, `.pt`, `.onnx` | PyTorch, RF-DETR | Для ONNX используется ONNX Runtime. |
| `d_fine` | `.pth`, `.pt`, `.onnx` | PyTorch | Совместимость checkpoint зависит от структуры и варианта модели. |
| `rtmdet` | `.pth`, `.onnx` | PyTorch, MMDetection; MMCV опционально | Для PyTorch checkpoint требуется соответствующий config-файл. |
| `onnx` | `.onnx` | ONNX Runtime | Общий адаптер для поддерживаемых YOLO/DETR output-контрактов и пользовательских моделей с sidecar manifest. |

Это форматы, объявленные реестром, а не гарантия загрузки любого файла с таким расширением. Checkpoint должен соответствовать конкретному адаптеру и версии библиотеки. Для ONNX должны совпадать preprocessing, input shape и output contract.

## 📦 Загрузка модели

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

Для CUDA передайте поддерживаемое значение устройства, например `device="cuda:0"`. Сам факт наличия GPU не гарантирует, что нужная сборка PyTorch/ONNX Runtime и зависимости адаптера установлены. Проверяйте доступность provider через `get_provider_status()` / `get_provider_statuses()` и системную диагностику CVCounter.

## ⚙️ Аппаратные backends

- **PyTorch CPU/CUDA** — используется нативными адаптерами, если соответствующие зависимости установлены.
- **ONNX Runtime** — использует доступные Execution Providers. Для выбора порядка можно передать `providers` при загрузке ONNX-модели, например `["CUDAExecutionProvider", "CPUExecutionProvider"]`.
- **DirectML / OpenVINO** — доступны только если соответствующий Execution Provider действительно присутствует в установленном ONNX Runtime. Проверяйте `onnxruntime.get_available_providers()`; установка одного пакета `openvino` сама по себе не доказывает наличие `OpenVINOExecutionProvider`.
- **TensorRT** — поддерживается через совместимые TensorRT engine-файлы Ultralytics и/или доступный TensorRT Execution Provider ONNX Runtime. Engine-файлы обычно привязаны к версии TensorRT, CUDA и GPU; переносимость между машинами не гарантируется.

OpenVINO IR `.xml/.bin` напрямую не загружается Detection Engine. Используйте ONNX-модель и ONNX Runtime с доступным OpenVINO Execution Provider.

## 🎯 Общий результат инференса

Адаптер возвращает `DetectionFrameResult`:

- `detections` — список объектов;
- `model_name`, `model_version`, `inference_backend`;
- `inference_time` в секундах и `inference_time_ms` в миллисекундах;
- `image_width`, `image_height`, `metadata`;
- `boxes_xyxy`, `confidences`, `classes`;
- `to_tracker_array()` — массив `[x1, y1, x2, y2, confidence, class_id]`;
- `to_legacy()` — tuple из boxes, confidences и classes.

Координаты `Detection.x1/y1/x2/y2` — пиксельные координаты исходного изображения, а не YOLO-нормализация 0–1. `Detection` нормализует порядок углов, но сам по себе не ограничивает координаты размерами изображения. Используйте `result.clip_to_image()`, если требуется обрезка по границам.

### Методы фильтрации изменяют объект

`filter_by_confidence()`, `filter_by_classes()` и `clip_to_image()` изменяют `result.detections` на месте и возвращают тот же объект. `filter_by_classes()` принимает ID классов, а не имена. Не используйте результат повторно как исходный после фильтрации, если нужна первоначальная выборка.

`suppress_duplicates(iou_threshold=0.65)` — отдельный in-place фильтр результата, который удаляет пересекающиеся боксы одного класса по IoU. Он не заменяет архитектурный NMS: используйте его как дополнительную постобработку, когда это действительно нужно.

## 🧩 ONNX и sidecar manifest

Generic ONNX adapter не является универсальным декодером любых выходов нейросети. Поддерживаемые значения `decoder`: `yolo_outputs`, `detr_outputs` и `end2end`. Для нестандартной модели добавьте рядом с весами sidecar-файл с именем `<имя_весов>.manifest.json`.

Пример: для `detector.onnx` используется `detector.manifest.json`.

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

Обязательные поля и вложенные объекты проверяются при чтении manifest. Значения output contract должны соответствовать реальному выходу модели; пример выше — только каркас, а не универсальная конфигурация для любого ONNX.

```python
from system.detection.registry import load_detector

detector = load_detector(
    "onnx",
    "models/detector.onnx",
    device="cpu",
    providers=["CPUExecutionProvider"],
)
```

## 📋 Метаданные модели

`get_model_metadata()`, `extract_model_classes()` и `load_model_manifest()` находятся в `system.detection.metadata`.

```python
from system.detection.metadata import (
    get_model_metadata,
    extract_model_classes,
    load_model_manifest,
)

weights = "models/detector.onnx"
metadata = get_model_metadata(weights)
classes, source = extract_model_classes(weights)
manifest = load_model_manifest(weights)  # Передаётся путь к весам, не к JSON sidecar.

print(metadata.get("format"))
print(classes, source)
print(manifest.decoder if manifest else "No sidecar manifest")
```

## 🛠️ Контракт собственного адаптера

`IDetector` требует реализации `unload()` и `is_loaded()`. Также адаптер должен реализовать по одному методу из каждой пары:

- `load_model()` или `load()`;
- `detect()` или `predict()`;
- `model_info()` или `get_model_info()`.

Вторые методы пары служат совместимыми алиасами. `get_classes()` по умолчанию берёт классы из `ModelInfo`; `configure()` и `warmup()` имеют пустую реализацию по умолчанию; `cleanup()` вызывает `unload()`. Метода `close()` в контракте нет.

Регистрация:

```python
from system.detection.registry import register_detector
from my_package.detector import MyDetector

register_detector("my_detector", MyDetector)
```

Factory вызывается без аргументов и должна возвращать экземпляр `IDetector`. Регистрация адаптера добавляет поддержку инференса; она **не** регистрирует training provider и не добавляет обучение/экспорт в `train.py`. Для этого нужна отдельная реализация и регистрация в `system/training/registry.py`.

## 🏛️ Руководство по собственной архитектуре

Подробный пример реализации `IDetector`, регистрации через `register_detector()` и проверки собственного адаптера приведён в [руководстве по интеграции архитектур](custom-architecture_ru.md).

## ✅ Проверка доступности

```python
from system.detection.registry import get_provider_statuses

for status in get_provider_statuses():
    print(status["id"], status["inference_available"], status["dependencies"])
```

Доступность зависит от установленных модулей и зарегистрированного адаптера. Для точной диагностики смотрите ошибку и список отсутствующих зависимостей в статусе provider.


---

## 📚 Дополнительная документация

- [Обзор платформы](../multi_architecture_guide_ru.md)
- [Версия на другом языке](detection.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
