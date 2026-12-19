# Интеграция собственной архитектуры в CVCounter

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-ML--Platform-458a7b.svg)](custom-architecture.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](custom-architecture.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](custom-architecture_ru.md) · [🇬🇧 English version](custom-architecture.md)

## 📚 Содержание

- [1. Как устроена интеграция](#1-как-устроена-интеграция)
- [2. Подключение собственного inference adapter](#2-подключение-собственного-inference-adapter)
- [3. Подключение собственного training provider](#3-подключение-собственного-training-provider)
- [4. Что нужно для настоящего внешнего plugin API](#4-что-нужно-для-настоящего-внешнего-plugin-api)
- [5. Рекомендуемая структура внешнего пакета](#5-рекомендуемая-структура-внешнего-пакета)
- [6. Минимальный checklist интеграции](#6-минимальный-checklist-интеграции)
- [См. также](#см-также)
- [Дополнительная документация](#дополнительная-документация)

---



Руководство предназначено для разработчиков, которые хотят подключить собственную модель или ML-фреймворк к CVCounter.

В платформе есть два независимых расширяемых направления:

- **Inference adapter** — загружает checkpoint и выполняет детекцию на кадре.
- **Training provider** — готовит входные данные, запускает обучение и возвращает checkpoint.

Они связаны результатом обучения, но регистрируются и проверяются отдельно. Наличие одного не означает наличие другого.

## 🧩 1. Как устроена интеграция

| Компонент | Контракт | Реестр | Назначение |
|---|---|---|---|
| Detection Engine | `IDetector` | `system/detection/registry.py` | Инференс |
| Training Engine | `BaseTrainingProvider` | `system/training/registry.py` | Обучение и экспорт |
| Dataset Engine | YOLO/COCO и внутренние аннотации | `system/datasets/` | Подготовка данных |

Основной поток:

1. Dataset Engine подготавливает изображения и аннотации.
2. Training provider обучает модель и возвращает `TrainingResult`.
3. Checkpoint проверяется соответствующим inference adapter.
4. Detection Engine возвращает единый `DetectionFrameResult`.
5. CVCounter использует результат в своём pipeline обработки кадров.

Не следует считать расширение архитектуры завершённым, пока checkpoint не прошёл отдельный тест инференса.

## 🛠️ 2. Подключение собственного inference adapter

### 2.1. Контракт IDetector

Интерфейс определён в `system/detection/interface.py`.

Адаптер обязан реализовать:

- `unload() -> None`;
- `is_loaded() -> bool`;
- один из методов загрузки: `load_model(weights, **kwargs)` или `load(weights, **kwargs)`;
- один из методов инференса: `detect(image, **kwargs)` или `predict(image, **kwargs)`;
- один из методов метаданных: `model_info()` или `get_model_info()`.

Второй метод в каждой паре является совместимым alias. Базовый класс предоставляет реализацию по умолчанию для `configure()`, `warmup()`, `get_classes()` и `cleanup()`.

Методы `detect()`/`predict()` получают изображение как NumPy array. В типичном pipeline CVCounter это кадр OpenCV в формате BGR. Адаптер отвечает за собственный preprocessing: изменение размера, преобразование цветового пространства, нормализацию и подготовку tensor.

### 2.2. Формат результата

Инференс должен возвращать `DetectionFrameResult` из `system/detection/result.py`.

Каждый объект — `Detection`:

- `class_id` — целочисленный ID класса;
- `class_name` — имя класса;
- `confidence` — confidence score;
- `x1`, `y1`, `x2`, `y2` — координаты bounding box в пикселях исходного изображения.

Координаты должны быть приведены к системе координат исходного кадра, а не оставаться в пространстве resized/letterboxed tensor. Corner coordinates должны быть абсолютными пиксельными значениями, не нормализованными 0–1.

Пример структуры результата:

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

### 2.3. Минимальный каркас адаптера

Ниже — каркас. Замените `MyRuntime` и преобразование выходов на API своего фреймворка. Это пример структуры интеграции, а не готовый decoder произвольной модели.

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

Важно:

- Освобождайте ресурсы GPU и runtime в `unload()`.
- Не возвращайте координаты после resize без обратного преобразования.
- Проверяйте пустой результат и кадры разных размеров.
- Учитывайте, что `DetectionFrameResult.filter_by_confidence()`, `filter_by_classes()` и `clip_to_image()` изменяют результат на месте.
- Не выполняйте NMS повторно, если он уже корректно выполнен моделью/runtime.
- Согласуйте class IDs и class names с конфигурацией камеры и датасетом.

### 2.4. Регистрация адаптера

В реестре `system/detection/registry.py` есть публичная функция:

```python
from system.detection.registry import register_detector
from my_package.detector import MyDetector

register_detector("my_detector", MyDetector)
```

Factory вызывается без аргументов и должна вернуть экземпляр `IDetector`. Поэтому зависимости передавайте через конфигурацию адаптера, собственную фабрику без аргументов или внутренний механизм создания объекта, а не ожидайте, что registry передаст параметры конструктора.

Регистрация действует только в текущем Python-процессе. Вызов в отдельном CLI-скрипте не регистрирует адаптер в web-процессе CVCounter.

Для интеграции в приложение:

1. Разместите пакет адаптера в окружении приложения.
2. Добавьте импорт и вызов `register_detector()` в bootstrap/startup-код web-приложения, который выполняется до создания detector.
3. Укажите alias в конфигурации камеры как `model_type`.
4. Укажите путь к checkpoint через `weights_path`.
5. Проверьте, что adapter зарегистрирован в том же процессе, где работает камера.

Встроенный список архитектур и автоматическое определение по расширению/имени файла не обновляются автоматически при вызове `register_detector()`. Для пользовательской архитектуры указывайте явный alias в `model_type`, не полагайтесь на автоопределение.

### 2.5. Тестирование адаптера

Минимальный smoke test:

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

Дополнительно проверьте:

- пустой кадр/отсутствие объектов;
- несколько объектов и несколько классов;
- крайние координаты;
- изображения с разным разрешением;
- повторную загрузку и выгрузку;
- отсутствие утечек памяти при длительной обработке;
- фактическую скорость на целевом оборудовании.

## 🎓 3. Подключение собственного training provider

### 3.1. Контракт BaseTrainingProvider

Общий контракт расположен в `system/training/base.py`.

Provider объявляет:

- `id` — уникальный идентификатор;
- `tasks` — поддерживаемые задачи;
- `dataset_formats` — принимаемые форматы;
- `export_formats` — поддерживаемые форматы экспорта.

Основные методы:

- `prepare(request)` — проверка и подготовка входных данных;
- `train(request) -> TrainingResult` — обучение;
- `export(weights, export_format, device)` — необязательный экспорт;
- `base_models()`, `curated_models()`, `supports_base_model()`, `download_base_model()` — каталог и загрузка стартовых checkpoint, если provider это поддерживает.

`BaseTrainingProvider.prepare()` проверяет соответствие задачи, формата датасета и формата экспорта объявленным возможностям. Provider должен дополнительно проверять наличие своих файлов, библиотек и параметров.

### 3.2. TrainingRequest

Training Engine передаёт provider объект `TrainingRequest`:

| Поле | Назначение |
|---|---|
| `config_name` | Имя конфигурации/run |
| `dataset_name` | Имя датасета |
| `dataset_root` | Корень датасета |
| `dataset_format` | Формат, например `yolo` или `coco` |
| `dataset_paths` | Пути к YAML/JSON и другим входным файлам |
| `classes` | Кортеж имён классов |
| `task` | Задача, например `detect` |
| `base_model` | Стартовый checkpoint или идентификатор модели |
| `epochs`, `img_size`, `batch`, `device` | Основные параметры обучения |
| `provider` | ID provider |
| `export_format` | Запрошенный формат экспорта или `None` |
| `project_root`, `run_dir` | Пути проекта и запуска |
| `options` | Дополнительные параметры provider |
| `progress_callback` | Callback прогресса |
| `cancel_check` | Функция проверки отмены |

Не предполагайте, что каждое поле обязательно заполнено для любого способа запуска. Валидируйте нужные значения в `prepare()`.

### 3.3. TrainingResult

Метод `train()` должен вернуть `TrainingResult`:

- `weights: Path` — обязательный путь к итоговому checkpoint;
- `run_dir: Path | None` — каталог запуска;
- `exported: Path | None` — экспортированный артефакт;
- `metrics: dict` — метрики и дополнительные результаты.

Возвращайте абсолютный или однозначно разрешаемый путь к реально существующему файлу. Не возвращайте временный файл, который удаляется при завершении worker.

### 3.4. Каркас provider

```python
from pathlib import Path
from typing import Any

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
        # The framework must create checkpoint before returning.

        if not checkpoint.is_file():
            raise RuntimeError("Training did not produce the expected checkpoint")

        return TrainingResult(
            weights=checkpoint,
            run_dir=run_dir,
            metrics={},
        )
```

Это каркас контракта, а не готовая реализация обучения. Вызов конкретного ML-фреймворка, обработка датасета и сохранение checkpoint остаются ответственностью provider.

### 3.5. Progress и cancellation

Если provider поддерживает прогресс, вызывайте:

```python
if request.progress_callback:
    request.progress_callback({
        "event": "epoch",
        "epoch": current_epoch,
        "epochs": request.epochs,
        "metrics": metrics,
    })
```

Формат событий должен быть согласован с потребителем прогресса. Не отправляйте большие массивы tensor или изображения через callback.

Проверяйте отмену между безопасными этапами:

```python
if request.cancel_check and request.cancel_check():
    from system.training.base import TrainingCancelledError
    raise TrainingCancelledError("Training cancelled")
```

Если underlying framework умеет отменять обучение через callback, свяжите его с `cancel_check`. Прерывание Python-потока само по себе не гарантирует корректную остановку GPU-задачи и сохранение checkpoint.

### 3.6. Как устроен текущий training registry

**Важное ограничение текущей версии:** в отличие от Detection Engine, Training Engine пока не предоставляет публичную функцию вида `register_training_provider()` или автоматическое обнаружение сторонних пакетов.

`system/training/registry.py` использует статический tuple `_BUILTIN_TRAINING_PROVIDERS`. Функции `resolve_provider_id()`, `get_provider_definition()`, `load_provider()`, `training_provider_ids()` и `resolve_training_provider()` работают только с определениями из этого списка.

Следовательно, одного наследования от `BaseTrainingProvider` недостаточно. Чтобы встроить новый provider в текущую версию ядра, потребуется:

1. Добавить модуль и класс provider в проект или поддерживаемый fork.
2. Добавить запись `BuiltinTrainingProvider` в `_BUILTIN_TRAINING_PROVIDERS`.
3. Указать уникальный `id`, aliases, module, class_name, зависимости, tasks, dataset_formats, export_formats и capability flags.
4. Добавить установку зависимостей в соответствующий механизм установки/requirements проекта.
5. Проверить, что пути конфигурации, моделей и runs соответствуют ожиданиям provider.
6. Если используется `TrainingEngine.start_training()`, расширить его `_resolve_provider()`: сейчас он содержит отдельные ветви для встроенных архитектур и по умолчанию возвращает Ultralytics provider.
7. Проверить CLI, web TrainingJobManager, список runs и применение полученных весов.

Не добавляйте provider в реестр с `supports_training=True`, пока метод `train()` действительно не реализован и не проверен.

### 3.7. Capability flags и зависимости

В определении provider используются, в частности:

- `supports_training`;
- `supports_finetuning`;
- `supports_export`;
- `supports_validation`;
- `dependencies`;
- `optional_dependencies`;
- `install_provider`.

Эти значения используются для отображения возможностей и проверки зависимостей. Не объявляйте экспорт или validation доступными, если provider фактически их не выполняет.

`dataset_formats` и `tasks` также участвуют в проверке совместимости. Указывайте только те форматы и задачи, которые реально обрабатываются provider.

### 3.8. Пути конфигураций и артефактов

Базовый класс предоставляет:

- `directories()`;
- `models_dir()`;
- `runs_dir()`;
- `base_models()`.

Каталоги разрешаются через `resolve_provider_training_paths()`. Используйте эти методы вместо жёстко заданных путей, чтобы учитывать project root и соглашения проекта.

Функции списка и поиска run в текущем registry ищут известные имена checkpoint в каталоге provider/task/run. Если ваш provider сохраняет веса в другой структуре или под другим именем, потребуется согласованно изменить обнаружение runs и связанные интерфейсы.

### 3.9. Проверка связки training + inference

Training provider и inference adapter независимы. После обучения:

1. Убедитесь, что `TrainingResult.weights` существует.
2. Определите формат checkpoint и требования к runtime.
3. Реализуйте или выберите совместимый `IDetector`.
4. Проверьте загрузку через `load_detector()`.
5. Сравните class IDs и names с датасетом.
6. Проверьте координаты на исходном изображении.
7. Проведите нагрузочный тест и проверьте освобождение ресурсов.

Не обещайте, что checkpoint одного provider можно загрузить одноимённым inference adapter. Например, наличие TorchVision training provider не делает произвольный TorchVision `.pth` автоматически совместимым с другим адаптером.

## 📦 4. Что нужно для настоящего внешнего plugin API

Если цель — дать стороннему разработчику возможность устанавливать пакет и подключать provider без изменения ядра CVCounter, текущей реализации недостаточно.

Для полноценного внешнего API потребуется отдельная доработка платформы:

- публичный training provider registry с `register_training_provider()`;
- механизм обнаружения установленных plugins (например, Python entry points);
- единый путь разрешения provider для CLI, web TrainingJobManager и Python API;
- единая capability/availability модель для сторонних providers;
- конфигурация зависимостей и безопасная обработка ошибок импорта;
- согласованный контракт каталогов, runs, checkpoint и метаданных;
- тесты регистрации, совместимости, запуска, отмены, экспорта и inference handoff.

Это отдельная функциональность ядра, а не только документация. До её реализации данный раздел описывает интеграцию provider в кодовую базу CVCounter или её поддерживаемый fork.

## 📋 5. Рекомендуемая структура внешнего пакета

Для inference adapter можно организовать пакет так:

```text
cvcounter-my-detector/
├── pyproject.toml
├── README.md
└── my_detector/
    ├── __init__.py
    └── detector.py
```

Для training provider добавьте отдельный модуль обучения и тесты контракта. Пока нет механизма внешнего discovery, установка пакета сама по себе не добавит provider в Training Engine: нужна регистрация в ядре, описанная выше.

## 🧩 6. Минимальный checklist интеграции

### Inference adapter

- [ ] Реализован контракт `IDetector`.
- [ ] Возвращается `DetectionFrameResult` с координатами исходного кадра.
- [ ] Корректно освобождаются ресурсы.
- [ ] Адаптер зарегистрирован через `register_detector()`.
- [ ] Импорт регистрации выполняется в процессе CVCounter.
- [ ] Alias явно указан в конфигурации камеры.
- [ ] Проверены CPU/GPU, разные размеры изображений и длительная работа.

### Training provider

- [ ] Реализован контракт `BaseTrainingProvider`.
- [ ] Валидируются входные данные и зависимости.
- [ ] Реализованы progress/cancellation, если они заявлены.
- [ ] Возвращается существующий checkpoint через `TrainingResult`.
- [ ] Capability flags соответствуют реальности.
- [ ] Provider добавлен в статический registry текущего ядра.
- [ ] Проверены CLI и web-путь запуска.
- [ ] Checkpoint загружается совместимым inference adapter.

## 📚 См. также

- [Практическое обучение: от видео до инференса](practical-training_ru.md)
- [Detection Engine](detection_ru.md)
- [Training Engine](training_ru.md)
- [Dataset Engine](datasets_ru.md)
- [Общий обзор мультиархитектурной платформы](../multi_architecture_guide_ru.md)


---

## 📚 Дополнительная документация

- [Обзор платформы](../multi_architecture_guide_ru.md)
- [Версия на другом языке](custom-architecture.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
