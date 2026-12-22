# Интерфейс расширения: assets, шаблоны, слоты, JavaScript SDK и HTTP-маршруты

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](ui.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](ui_ru.md) · [🇬🇧 English version](ui.md)

UI-интеграции объявляются в манифесте. Их код выполняется в контексте веб-приложения CVCounter, а не внутри Python-воркера. Объявляйте `assets`, `ui` и `routes` внутри `contributes`.

## 🖥️ CSS и JavaScript

```json
{
  "contributes": {
    "assets": {
      "css": ["assets/css/example.css"],
      "js": ["assets/js/example.js"]
    }
  }
}
```

Файлы должны существовать в каталоге расширения. Указывайте только публичные CSS/JS. Ресурсы подключаются, пока расширение включено.

Структура:

```text
extensions/example/
└── assets/
    ├── css/example.css
    └── js/example.js
```

JS-файлы расширений загружаются с `defer` после встроенного помощника `extension-sdk.js`. Рекомендации:

- Префиксуйте CSS-классы и JS-события ID расширения.
- Не помещайте секреты, приватную конфигурацию и веса моделей в публичные ресурсы.
- Не полагайтесь на порядок загрузки разных расширений, если он явно не гарантирован.

## 🧩 JavaScript SDK

`static/assets/js/extension-sdk.js` загружается на каждой странице до ресурсов расширений и предоставляет `window.CVCounterExtensions` (также доступно как `window.CVCounter.extensions`).

```javascript
const sdk = window.CVCounterExtensions;
const ext = sdk.forExtension("example");

// Реакция на событие расширения из воркера или другого расширения.
ext.on("extension.example.status", (event) => {
    console.log(event.name, event.payload);
});

// Необязательный фильтр по камере.
ext.on("extension.example.plate_recognized", (event) => { /* ... */ }, {
    cameraId: sdk.location,
});

// Основные события страницы счётчика.
ext.onCore("counter:saved", () => { /* ... */ });

// Чтение/обновление полей счётчика расширения.
const plate = ext.field("vehicle_plate");
if (plate) ext.setFieldValue(plate, "A123BC");

// Вызов Flask-маршрута расширения (смонтирован под /extensions/example).
const status = await ext.fetchJson("/status");
```

Поверхность SDK:

| Элемент | Назначение |
|---|---|
| `sdk.version` | Версия SDK (`1.0.0`). |
| `sdk.location` | Текущая локация счётчика из `COUNTER_PAGE_OPTIONS` или `null`. |
| `sdk.options` | Параметры инициализации страницы. |
| `sdk.socket()` | Общее соединение Socket.IO (`window.socket`). |
| `sdk.on(name, handler, {cameraId, once})` | Подписка на сообщения Socket.IO `extension_event` по точному имени или шаблону `*`. Возвращает функцию отписки. |
| `sdk.once(name, handler, options)` | Одноразовая подписка. |
| `sdk.off(name, handler)` | Удалить обработчик, зарегистрированный через `on`. |
| `sdk.onCore(name, handler, {once})` | Подписка на DOM-события ядра (`counter:saved`, `counter:reset`, `counter:new-batch`). Возвращает функцию отписки. |
| `sdk.emitCore(name, detail)` | Отправить DOM `CustomEvent` на `document`. |
| `sdk.fields(extensionId)` | Все элементы формы счётчика с `data-extension-field="<id>.*"`. |
| `sdk.field(extensionId, key)` | Один элемент формы счётчика. |
| `sdk.setFieldValue(target, value, {dispatch})` | Установить значение поля и отправить события `input`/`change`. |
| `sdk.toast(message, type)` | Показать Bootstrap-toast через `window.showToast`, если доступно. |
| `sdk.ready(callback)` | Выполнить после готовности DOM. |
| `sdk.fetchJson(url, options)` | Обёртка над fetch: сериализует JSON-тело, разбирает JSON-ответ и выбрасывает ошибку при HTTP-ошибке. |
| `sdk.forExtension(extensionId)` | Помощник для расширения: `fields()`, `field(key)`, `url(path)`, `fetchJson(path, options)`, `on`, `once`, `off`, `onCore`, `toast`, `ready` и `setFieldValue`. |

Имя события Socket.IO — `extension_event`; payload — объект события EventBus (`id`, `name`, `payload`, `source_extension`, `timestamp`). Скрипты расширений могут слушать Socket.IO и напрямую, без SDK.

## 📌 Jinja-компоненты и именованные слоты

Объявление:

```json
{
  "contributes": {
    "ui": {
      "components": [
        {
          "id": "status_panel",
          "template": "components/status_panel.html",
          "placement": "counter.sidebar.top"
        }
      ]
    }
  }
}
```

Файл: `extensions/example/templates/components/status_panel.html`.

### Глобальные размещения

| Размещение | Место |
|---|---|
| `head` | Внутри head, после CSS расширений |
| `body_start` | Сразу после открывающего body |
| `before_content` | Перед основным содержимым |
| `after_content` | После основного содержимого |
| `body_end` | В конце body |

### Именованные слоты

| Слот | Место |
|---|---|
| `page.header.actions` | Область действий шапки страницы |
| `dashboard.before_cards` | Дашборд, перед секцией счётчиков |
| `dashboard.after_cards` | Дашборд, после секции счётчиков |
| `counter.sidebar.top` | Страница счётчика, верх правой боковой панели |
| `counter.sidebar.bottom` | Страница счётчика, низ правой боковой панели |
| `counter.settings.top` | Форма настроек счётчика, перед встроенными полями |
| `counter.settings.bottom` | Форма настроек счётчика, после настроек расширений |
| `settings.before_tabs` | Страница настроек, перед макетом вкладок |
| `settings.after_tabs` | Страница настроек, после макета вкладок |

Шаблоны отрисовывают слот общим макросом:

```jinja
{% from 'partials/extension_slot.html' import render_slot with context %}
{{ render_slot('counter.sidebar.top') }}
```

Каждый компонент оборачивается в `<div class="extension-slot" data-extension-slot="..." data-extension-id="..." data-extension-component="...">`. Внутри шаблона компонента доступны `slot_extension_id` и `slot_component_id`, а также обычный контекст Jinja-запроса (например, `location`, `extension_settings`, переводы).

Компоненты используют обычный контекст Jinja-запроса и автоэкранирование. Это доверенные серверные шаблоны, а не песочница. Не применяйте `safe` к пользовательским данным.

Путь должен быть относительным HTML-путём в templates, без абсолютных путей, `..`, `.`, пустых сегментов и обратных слэшей. Каталоги шаблонов регистрируются при запуске приложения; изменения требуют перезапуска.

## 📌 Пользовательский шаблон поля счётчика

`counter_fields[].template` указывает на HTML-файл в `templates/`, например:

`components/plate_field.html`

Шаблон загружается с пространством имён:

`extension_ui/<extension_id>/components/plate_field.html`

Шаблоны полей счётчика получают подготовленные значения, включая `extension_id`, `key`, `name`, `label`, `type`, `event`, `source`, `camera_id` и `template`; `extension_event` и `extension_source` также используются JavaScript-интеграцией. Сравните с [эталонным шаблоном](../../extensions/license_plate/templates/components/vehicle_plate_field.html).

Если путь небезопасен или файл отсутствует, используется стандартное текстовое поле. Шаблон получает объект `field`. Поля с `persist: "event"` вообще не отображаются в форме оператора; они подмешиваются на сервере при сохранении счётчика.

## 🖥️ HTTP-маршруты

```json
{
  "contributes": {
    "routes": "extensions.example.routes:bp"
  }
}
```

В модуле:

```python
from flask import Blueprint, jsonify
from system.auth import login_required

bp = Blueprint("example", __name__)

@bp.get("/status")
@login_required
def status():
    return jsonify({"ok": True})
```

Blueprint монтируется под `/extensions/<id>`; итоговый URL — `/extensions/example/status`.

Также принимается фабрика Blueprint. Если у неё есть позиционный параметр, менеджер передаёт ExtensionManager.

Запросы к маршрутам выключенного расширения возвращают 404. Авторизация должна объявляться явно на каждом защищённом обработчике. Проверка включённости не является аутентификацией.

Путь `/extensions/<id>/assets/...` зарезервирован для статических файлов расширения.

## 📌 Переводы

Размещайте файлы в `langs/ru.json` и `langs/en.json`. Пространство имён переводов:

`extension.<id>.<source string>`

Сохраняйте исходные строки стабильными и используйте совпадающие ключи в языковых файлах.

## 🖥️ Рекомендации по фронтенду

- Не предполагайте, что элемент DOM есть на каждой странице; проверяйте перед инициализацией.
- Избегайте повторной регистрации обработчиков, если код может инициализироваться несколько раз.
- Проверяйте `camera_id` события перед заполнением полей конкретной камеры.
- Считайте payload событий недоверенным и вставляйте текст через `textContent`, а не небезопасный HTML.
- Предпочитайте SDK (`on`, `onCore`, `forExtension`) вместо создания дополнительных Socket.IO-соединений.
- Не полагайтесь на порядок слотов между разными расширениями.


---

## 📚 Дополнительная документация

- [Руководство разработчика](../extensions_ru.md)
- [Версия на другом языке](ui.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
