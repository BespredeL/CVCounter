# Мультиархитектурная платформа CVCounter

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-Multi--Architecture-458a7b.svg)](multi_architecture_guide.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](multi_architecture_guide.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇷🇺 Русская версия](multi_architecture_guide_ru.md) · [🇬🇧 English version](multi_architecture_guide.md)

## 📚 Содержание

- [1. Три независимых компонента](#1-три-независимых-компонента)
- [2. Быстрый старт: инференс](#2-быстрый-старт-инференс)
- [3. Быстрый старт: обучение](#3-быстрый-старт-обучение)
- [4. Практические руководства](#4-практические-руководства)
- [5. Как выбрать архитектуру и backend](#5-как-выбрать-архитектуру-и-backend)
- [6. Документация по компонентам](#6-документация-по-компонентам)
- [7. Аппаратные ускорители и зависимости](#7-аппаратные-ускорители-и-зависимости)
- [8. Исходный код и диагностика](#8-исходный-код-и-диагностика)
- [Дополнительная документация](#дополнительная-документация)

---

CVCounter использует независимые компоненты для инференса, обучения и работы с датасетами. Это позволяет подключать разные семейства моделей и runtime-бэкенды, не привязывая всё приложение к одной ML-библиотеке.

Это стартовая страница: здесь описана общая схема и приведён короткий путь к запуску. Полные контракты и ограничения вынесены в отдельные справочники.

## 🧠 1. Три независимых компонента

| Компонент | За что отвечает | Код |
|---|---|---|
| Detection Engine | Загрузка модели и инференс на кадре | `system/detection/` |
| Training Engine | Обучение и fine-tuning через training providers | `system/training/` |
| Dataset Engine | Проверка, разделение и конвертация датасетов | `system/datasets/` |

Важно: наличие inference adapter не означает, что для этой архитектуры доступно обучение или экспорт. У каждого движка собственный реестр и собственная матрица возможностей.

## 🚀 2. Быстрый старт: инференс

Пример запуска Ultralytics-модели:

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
    raise RuntimeError("Не удалось прочитать изображение")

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

Путь к весам должен существовать, а зависимости выбранного адаптера — быть установлены. Для CUDA укажите, например, `device="cuda:0"`, если установлен совместимый PyTorch/ONNX Runtime.

## 🚀 3. Быстрый старт: обучение

Перед запуском проверьте доступные провайдеры:

```bash
python train.py providers
python train.py list --provider ultralytics
```

Пример обучения Ultralytics на YOLO-датасете:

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

`--config` — имя YAML-конфига в каталоге конфигурации provider, а не произвольный путь к файлу. Для COCO CLI использует каталог `storage/datasets/<dataset_name>/coco/annotations/` с файлами train и val.

## 🧪 4. Практические руководства

| Задача | Руководство |
|---|---|
| Пройти полный цикл от собственного видео до работающей модели | [Практическое обучение: от видео до инференса](ml-platform/practical-training_ru.md) |
| Реализовать собственный inference adapter или training provider | [Интеграция собственной архитектуры](ml-platform/custom-architecture_ru.md) |

Inference adapter можно зарегистрировать через register_detector(). Training providers в текущей версии перечисляются в статическом реестре; внешняя регистрация без изменения ядра пока не поддерживается.

## ⚙️ 5. Как выбрать архитектуру и backend

- Выбирайте архитектуру по семейству модели и формату checkpoint.
- Выбирайте backend по доступным библиотекам и аппаратному обеспечению.
- Проверяйте реальный статус зависимостей в CVCounter: установленная видеокарта сама по себе не означает, что нужный runtime доступен.
- Для ONNX пользовательских моделей согласуйте preprocessing, input/output contract и decoder через sidecar manifest.
- Не путайте ONNX Runtime Execution Provider (CUDA, OpenVINO, DirectML, TensorRT) с архитектурой модели.

Подробные таблицы форматов, совместимости и ограничений находятся в справочниках ниже.

## 🧠 6. Документация по компонентам

| Задача | Документ |
|---|---|
| Выбрать архитектуру, загрузить модель, понять DetectionResult, подключить собственный adapter или ONNX | [Detection Engine](ml-platform/detection_ru.md) |
| Проверить training providers, подготовить входные данные, обучить, дообучить и экспортировать модель | [Training Engine](ml-platform/training_ru.md) |
| Подготовить YOLO/COCO, проверить качество, разделить последовательности и конвертировать датасет | [Dataset Engine](ml-platform/datasets_ru.md) |

## ⚙️ 7. Аппаратные ускорители и зависимости

В проекте предусмотрены PyTorch CPU/CUDA, ONNX Runtime и дополнительные runtime-пакеты для ускорения. Конкретный набор зависит от ОС, GPU, драйверов и установленного provider.

Устанавливайте зависимости в то же Python-окружение, где работает CVCounter. Для необязательных runtime используйте соответствующие requirements-файлы и/или раздел AI Runtimes в System Information. После установки некоторых библиотек требуется перезапуск приложения.

Не считайте установку пакета гарантией доступности execution provider: проверяйте фактический список через `onnxruntime.get_available_providers()` и диагностику приложения.

## 🔎 8. Исходный код и диагностика

- Реестр inference adapters: `system/detection/registry.py`
- Контракт detector: `system/detection/interface.py`
- Формат результата: `system/detection/result.py`
- Реестр training providers: `system/training/registry.py`
- CLI обучения: `train.py`
- Проверка и конвертация датасетов: `system/datasets/`

Начинайте диагностику с доступности provider, списка отсутствующих зависимостей, формата весов и соответствия датасета выбранному training provider.

---

[English documentation](multi_architecture_guide.md) · [Detection Engine](ml-platform/detection_ru.md) · [Training Engine](ml-platform/training_ru.md) · [Dataset Engine](ml-platform/datasets_ru.md)


---

## 📚 Дополнительная документация

- [Detection Engine](ml-platform/detection_ru.md), [Training Engine](ml-platform/training_ru.md) и [Dataset Engine](ml-platform/datasets_ru.md)
- [Репозиторий CVCounter](https://github.com/BespredeL/CVCounter)
