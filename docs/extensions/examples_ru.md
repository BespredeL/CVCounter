# Практические примеры расширений

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](examples.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](examples_ru.md) · [🇬🇧 English version](examples.md)

## 📚 Содержание

- [Общие правила](#общие-правила)
- [1. Hello — фоновый worker](#1-hello-фоновый-worker)
- [2. Frame Counter — получение кадров камеры](#2-frame-counter-получение-кадров-камеры)
- [3. Configurable — глобальные и камерные настройки](#3-configurable-глобальные-и-камерные-настройки)
- [4. Full UI — worker, counter field, HTTP и frontend](#4-full-ui-worker-counter-field-http-и-frontend)
- [5. Webhook demo — worker, Host API, именованный слот и JavaScript SDK](#5-webhook-demo--worker-host-api-именованный-слот-и-javascript-sdk)
- [Установка и запуск](#установка-и-запуск)
- [Диагностика](#диагностика)
- [Дополнительная документация](#дополнительная-документация)

---



Все примеры используют единый формат манифеста: объявления находятся внутри `contributes`. Пример 5 также демонстрирует Host API, именованные UI-слоты и JavaScript SDK. Они дополняют [основное руководство](../extensions_ru.md) и справочники: [манифест](manifest_ru.md), [настройки](settings_ru.md), [Runtime API](runtime_ru.md), [UI и интеграции](ui_ru.md).

> **Безопасность:** расширения — доверенный Python-код. Режим process не является песочницей.

## Общие правила

- Каталог локального расширения — extensions/<id>/; имя каталога совпадает с id манифеста.
- Точка входа имеет формат python.module:Factory.
- Worker реализует run(stop_event, emit), регулярно проверяет stop_event и использует таймауты.
- Кадры получайте через context.frames, не открывая второе подключение к камере.
- События должны содержать небольшие JSON-сериализуемые данные.
- После изменения манифеста перезапустите CVCounter.

---

## 1. Hello — фоновый worker

### Структура

~~~text
extensions/hello_extension/
├── __init__.py
├── manifest.json
└── extension.py
~~~

Создайте пустой __init__.py.

### manifest.json

~~~json
{
  "id": "hello_extension",
  "name": "Hello Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.hello_extension.extension:HelloExtension",
  "execution": "process",
  "contributes": {
    "capabilities": []
  }
}
~~~

### extension.py

~~~python
class HelloExtension:
    def initialize(self, context):
        self.extension_id = context.extension_id

    def run(self, stop_event, emit):
        emit({"type": "ready", "message": "Hello from CVCounter"})

        heartbeat = 0
        while not stop_event.wait(10):
            heartbeat += 1
            emit({"type": "heartbeat", "number": heartbeat})
~~~

### Проверка

1. Перезапустите CVCounter.
2. Включите Hello Extension в настройках расширений.
3. Проверьте состояние worker и события через API расширений или журнал.
4. Отключите расширение и убедитесь, что worker завершился.

stop_event.wait(10) задаёт интервал и позволяет быстро прервать ожидание при остановке. Не заменяйте его бесконечным блокирующим вызовом.

---

## 2. Frame Counter — получение кадров камеры

Пример подписывается на кадры существующих камер и отправляет событие с размером изображения каждые 30 полученных кадров.

### Структура

~~~text
extensions/frame_counter/
├── __init__.py
├── manifest.json
└── extension.py
~~~

### manifest.json

~~~json
{
  "id": "frame_counter",
  "name": "Frame Counter",
  "version": "1.0.0",
  "entrypoint": "extensions.frame_counter.extension:FrameCounter",
  "execution": "process",
  "frame_delivery": "latest",
  "contributes": {
    "capabilities": ["frame_consumer"]
  }
}
~~~

### extension.py

~~~python
import queue


class FrameCounter:
    def initialize(self, context):
        self.context = context

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            camera_id = packet.camera_id
            processed[camera_id] = processed.get(camera_id, 0) + 1
            height, width = packet.frame.shape[:2]

            if processed[camera_id] % 30 == 0:
                emit({
                    "type": "frame_sampled",
                    "camera_id": camera_id,
                    "sequence": int(packet.sequence),
                    "width": int(width),
                    "height": int(height),
                    "processed": processed[camera_id]
                })
~~~

### Как это работает

1. Capability frame_consumer включает подписку на FrameBroker.
2. Worker получает очередь из context.frames.
3. FramePacket содержит camera_id, sequence, timestamp, frame и metadata.
4. Очередь читается с таймаутом, чтобы worker мог реагировать на остановку.
5. В событие передаются метаданные, а не само изображение.

Считайте packet.frame неизменяемым. Если алгоритму нужно изменить изображение, сначала создайте копию. Не храните кадры в неограниченном списке. Политика latest даёт каждой камере собственный слот, но не гарантирует доставку каждого кадра: новые кадры могут отбрасываться, пока предыдущий кадр этой камеры ещё стоит в очереди.

---

## 3. Configurable — глобальные и камерные настройки

Глобальный порог общий для расширения. Флаг enabled задаёт значение по умолчанию для камер, а sample_every позволяет переопределить интервал обработки на конкретной камере.

### manifest.json

~~~json
{
  "id": "configurable_extension",
  "name": "Configurable Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.configurable_extension.extension:ConfigurableExtension",
  "execution": "process",
  "contributes": {
    "capabilities": ["frame_consumer"],
    "settings": {
      "tabs": [
        {
          "id": "configurable_options",
          "title": "Processing options"
        }
      ],
      "fields": [
        {
          "key": "threshold",
          "label": "Brightness threshold",
          "type": "number",
          "scope": "extension",
          "tab": "configurable_options",
          "default": 120,
          "min": 0,
          "max": 255,
          "step": 1
        },
        {
          "key": "enabled",
          "label": "Enable on new cameras",
          "type": "checkbox",
          "scope": "camera_default",
          "tab": "camera_default",
          "default": false
        },
        {
          "key": "sample_every",
          "label": "Sample every N frames",
          "type": "integer",
          "scope": "camera",
          "tab": "camera",
          "default": 10,
          "min": 1,
          "max": 300
        }
      ]
    }
  }
}
~~~

### extension.py

~~~python
import queue


class ConfigurableExtension:
    def initialize(self, context):
        self.context = context
        self.threshold = float(context.config.get("threshold", 120))

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            camera_id = packet.camera_id
            settings = self.context.camera_settings.get(camera_id, {})
            if not settings.get("enabled", False):
                continue

            processed[camera_id] = processed.get(camera_id, 0) + 1
            sample_every = max(1, int(settings.get("sample_every", 10)))
            if processed[camera_id] % sample_every:
                continue

            brightness = float(packet.frame.mean())
            emit({
                "type": "brightness_sample",
                "camera_id": camera_id,
                "sequence": int(packet.sequence),
                "brightness": round(brightness, 2),
                "above_threshold": brightness >= self.threshold
            })
~~~

### Где находятся значения

| Scope | Где задаётся | Где читать |
|---|---|---|
| extension | Общие настройки расширения | context.config |
| camera_default | Значение по умолчанию для камер | context.camera_settings[camera_id] |
| camera | Переопределение конкретной камеры | context.camera_settings[camera_id] |

Менеджер передаёт объединённые камерные настройки: значения камеры имеют приоритет над defaults. Изменение настроек работающего worker может вызвать его перезапуск, чтобы передать новый контекст. Подробности — в [справочнике настроек](settings_ru.md).

---

## 4. Full UI — worker, counter field, HTTP и frontend

Составной пример: worker получает кадры, отправляет событие с измерением яркости, ядро отображает значение в текстовом поле счётчика, а расширение добавляет защищённый HTTP endpoint и UI-компонент.

Это демонстрация интеграций, а не алгоритм детекции объектов.

### Структура

~~~text
extensions/full_ui_extension/
├── __init__.py
├── manifest.json
├── extension.py
├── routes.py
├── assets/
│   ├── css/full-ui.css
│   └── js/full-ui.js
└── templates/
    └── components/status_panel.html
~~~

Создайте пустой __init__.py.

### manifest.json

~~~json
{
  "id": "full_ui_extension",
  "name": "Full UI Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.full_ui_extension.extension:FullUIExtension",
  "execution": "process",
  "frame_delivery": "latest",
  "contributes": {
    "capabilities": ["frame_consumer"],
    "settings": {
      "tabs": [
        {
          "id": "full_ui_options",
          "title": "Full UI options"
        }
      ],
      "fields": [
        {
          "key": "sample_every",
          "label": "Sample every N frames",
          "type": "integer",
          "scope": "extension",
          "tab": "full_ui_options",
          "default": 15,
          "min": 1,
          "max": 300
        },
        {
          "key": "enabled",
          "label": "Enable on new cameras",
          "type": "checkbox",
          "scope": "camera_default",
          "tab": "camera_default",
          "default": false
        }
      ]
    },
    "counter_fields": [
      {
        "key": "brightness",
        "label": "Average brightness",
        "event": "brightness_sampled",
        "source": "brightness"
      }
    ],
    "routes": "extensions.full_ui_extension.routes:bp",
    "assets": {
      "css": ["assets/css/full-ui.css"],
      "js": ["assets/js/full-ui.js"]
    },
    "ui": {
      "components": [
        {
          "id": "status_panel",
          "template": "components/status_panel.html",
          "placement": "after_content"
        }
      ]
    }
  }
}
~~~

### extension.py

~~~python
import queue


class FullUIExtension:
    def initialize(self, context):
        self.context = context
        self.sample_every = max(1, int(context.config.get("sample_every", 15)))

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            settings = self.context.camera_settings.get(packet.camera_id, {})
            if not settings.get("enabled", False):
                continue

            processed[packet.camera_id] = processed.get(packet.camera_id, 0) + 1
            if processed[packet.camera_id] % self.sample_every:
                continue

            brightness = round(float(packet.frame.mean()), 2)
            emit({
                "type": "brightness_sampled",
                "camera_id": packet.camera_id,
                "sequence": int(packet.sequence),
                "brightness": brightness,
                "field_values": {"brightness": str(brightness)}
            })
~~~

### routes.py

~~~python
from flask import Blueprint, jsonify
from system.auth import login_required

bp = Blueprint("full_ui_extension", __name__)


@bp.get("/status")
@login_required
def status():
    return jsonify({
        "id": "full_ui_extension",
        "status": "available"
    })
~~~

Итоговый адрес: /extensions/full_ui_extension/status. Авторизация указывается явно в обработчике. Сам факт включённости расширения не заменяет проверку доступа.

### templates/components/status_panel.html

~~~html
<section class="full-ui-extension-panel" data-full-ui-extension>
  <h2>Full UI Extension</h2>
  <p>Sample extension UI is loaded.</p>
  <button type="button" data-full-ui-refresh>Check endpoint</button>
  <output data-full-ui-status aria-live="polite"></output>
</section>
~~~

### assets/css/full-ui.css

~~~css
.full-ui-extension-panel {
  margin-block: 1rem;
  padding: 1rem;
  border: 1px solid var(--border-color, #ccc);
  border-radius: 0.5rem;
}

.full-ui-extension-panel output {
  display: block;
  margin-top: 0.5rem;
}
~~~

### assets/js/full-ui.js

~~~javascript
(() => {
  const panel = document.querySelector("[data-full-ui-extension]");
  if (!panel || panel.dataset.initialized === "true") return;

  panel.dataset.initialized = "true";
  const button = panel.querySelector("[data-full-ui-refresh]");
  const output = panel.querySelector("[data-full-ui-status]");

  button?.addEventListener("click", async () => {
    output.textContent = "Checking...";
    try {
      const response = await fetch(
        "/extensions/full_ui_extension/status",
        { credentials: "same-origin" }
      );
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      output.textContent = "Status: " + data.status;
    } catch (error) {
      output.textContent = "Request failed: " + error.message;
    }
  });
})();
~~~

### Что демонстрирует пример

1. Worker получает кадры через FrameBroker и отправляет компактное событие.
2. Событие содержит camera_id и field_values.brightness. Декларация counter_fields связывает его с текстовым полем счётчика.
3. Камерный флаг enabled управляет обработкой конкретной камеры.
4. Blueprint монтируется под /extensions/full_ui_extension.
5. Jinja-компонент вставляется в placement after_content, CSS и JS подключаются из assets.
6. JavaScript проверяет наличие DOM, защищается от повторной инициализации и вставляет ответ через textContent.

Поле счётчика появится только для камеры, где расширение включено и камерный enabled активирован. В текущей реализации counter_fields создаёт текстовые поля; типы number и другие типы не поддерживаются.

---

## 5. Webhook demo — worker, Host API, именованный слот и JavaScript SDK

Готовый пример находится в [`examples/extensions/webhook_demo/`](../examples/extensions/webhook_demo/). Чтобы загрузить его, скопируйте каталог в `extensions/webhook_demo/`.

### Структура

```text
examples/extensions/webhook_demo/
├── __init__.py
├── manifest.json
├── extension.py
├── assets/js/webhook-demo.js
└── templates/components/status.html
```

### Что демонстрирует пример

1. **Манифест без версии**: все объявления внутри `contributes` (`capabilities`, `settings`, `events`, `assets`, `ui`).
2. **Новые типы полей**: `endpoint` (`text`, обязательное), `token` (`secret`, пустое поле сохраняет прежнее значение), `headers` (`json`-объект) и `events` (`list` строк).
3. **Контракт событий**: `contributes.events.publishes` / `subscribes` объявляет `extension.webhook_demo.*`, а также `counter.*` / `camera.stopped` / `settings.changed`.
4. **Host API**: `context.host` используется для `host.get_config()`, `host.storage_set()`, `host.subscribe()`, `host.wait_event()` и `host.log()`.
5. **Именованный UI-слот**: виджет статуса объявляет `"placement": "counter.sidebar.bottom"`.
6. **JavaScript SDK**: `assets/js/webhook-demo.js` использует `window.CVCounterExtensions.forExtension("webhook_demo")` с `.on(...)` для событий worker и `.onCore("counter:saved", ...)` для событий страницы счётчика.

### Как это работает

- Worker подписывается через Host API на `counter.*`, `camera.stopped` и `settings.changed`.
- Подходящие события отправляются методом POST в JSON на указанный endpoint до трёх попыток; передаются дополнительные заголовки и Bearer-токен, если они заданы.
- Счётчики доставок и статус сохраняются в хранилище расширения и публикуются как `extension.webhook_demo.status`, чтобы обновлять виджет в слоте.
- Рабочие логи пишутся через `host.log(...)` и попадают в журнал приложения, не публикуясь в EventBus.

### Проверка

1. Включите расширение, укажите URL endpoint (например, локальный приёмник запросов) и сохраните настройки.
2. Откройте страницу счётчика: виджет появится внизу правой боковой панели.
3. Сохраните подсчёт или остановите камеру — убедитесь, что webhook получил событие, а виджет обновился.

---

## Установка и запуск

Для каждого примера:

1. Создайте каталог в extensions/ с именем, совпадающим с ID.
2. Добавьте файлы из примера и пустой __init__.py.
3. Проверьте JSON манифеста и пути файлов.
4. Установите дополнительные зависимости, если они нужны алгоритму.
5. Перезапустите CVCounter.
6. Включите расширение в настройках и проверьте состояние.
7. Для примеров с кадрами активируйте камерную настройку enabled на нужной камере.

Само ядро передаёт кадры как NumPy BGR array. Если используете OpenCV, PyTorch или OCR-библиотеки, объявите и документируйте их зависимости отдельно.

## Диагностика

| Проблема | Что проверить |
|---|---|
| Расширение не обнаружено | Имя каталога, id, JSON-синтаксис, ошибки валидации манифеста и перезапуск. |
| Ошибка импорта | entrypoint, __init__.py, зависимости и Python-окружение. |
| Worker сразу failed | Ошибки initialize()/run(), наличие context.frames и настройки. |
| Кадры не приходят | frame_consumer, активность камеры и камерный enabled. |
| Поле счётчика пустое | event, camera_id и ключ в field_values. |
| HTTP endpoint возвращает 404 | Расширение включено, routes указан в манифесте, приложение перезапущено. |
| UI не появился | ui.components, существование файла в templates/ и состояние расширения. |
| JS не работает | Консоль браузера, наличие элемента, URL endpoint и авторизацию. |

## Дополнительная документация

- [Манифест](manifest_ru.md)
- [Настройки](settings_ru.md)
- [Runtime API](runtime_ru.md)
- [UI и интеграции](ui_ru.md)
- [Основное руководство](../extensions_ru.md)
- [Эталон: License Plate](../../extensions/license_plate/)
