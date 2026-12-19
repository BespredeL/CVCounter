# Интерфейс расширения: assets, шаблоны и HTTP

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](ui.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](ui_ru.md) · [🇬🇧 English version](ui.md)

UI-интеграции объявляются в манифесте. Код интерфейса выполняется в контексте веб-приложения CVCounter, а не внутри Python worker.

## 🖥️ CSS и JavaScript

```json
{
  "assets": {
    "css": ["assets/css/example.css"],
    "js": ["assets/js/example.js"]
  }
}
```

Файлы должны существовать в каталоге расширения. В манифесте перечисляются только публичные CSS/JS-файлы. Активы подключаются, когда расширение включено.

Структура:

```text
extensions/example/
└── assets/
    ├── css/example.css
    └── js/example.js
```

Рекомендации:
- Используйте префикс расширения для CSS-классов и JS-событий.
- Не помещайте секреты, приватную конфигурацию и веса моделей в публичные assets.
- Не полагайтесь на порядок загрузки между разными расширениями, если он явно не гарантирован.

## 🖥️ Jinja-компоненты

Объявление:

```json
{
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
```

Файл: `extensions/example/templates/components/status_panel.html`.

Доступные placement:

| Placement | Расположение |
|---|---|
| `head` | Внутри head, после CSS расширения |
| `body_start` | Сразу после открывающего body |
| `before_content` | Перед основным содержимым |
| `after_content` | После основного содержимого |
| `body_end` | В конце body |

Компоненты используют обычный Jinja request context и autoescaping. Это доверенный серверный шаблон, не sandbox. Не применяйте `safe` к пользовательским данным.

Путь должен быть относительным HTML-путём внутри templates, без абсолютных путей, `..`, `.`, пустых сегментов и обратных слешей. Каталог шаблонов регистрируется при старте приложения; изменения требуют перезапуска.

## 🎯 Пользовательский шаблон поля счётчика

`settings_schema.counter_fields[].template` задаёт HTML-файл внутри `templates/`, например:

`components/plate_field.html`

Шаблон подключается под namespace:

`extension_ui/<extension_id>/components/plate_field.html` Для контр-поля доступны подготовленные значения `extension_id`, `key`, `name`, `label`, `type`, `event`, `source`, `camera_id` и `template`; также используются `extension_event` и `extension_source` для JS-интеграции. Сверяйте конкретные атрибуты с [эталонным шаблоном](../../extensions/license_plate/templates/components/vehicle_plate_field.html).

Если путь небезопасен или файл отсутствует, используется стандартное текстовое поле. В шаблон передаётся объект `field`.

## 🔗 HTTP-маршруты

В манифесте:

```json
{
  "routes": "extensions.example.routes:bp"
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

Blueprint монтируется под `/extensions/<id>`; итоговый URL: `/extensions/example/status`.

Можно указать фабрику Blueprint. Если у фабрики есть позиционный параметр, менеджер передаст ExtensionManager.

Запросы к маршрутам выключенного расширения получают 404. При этом авторизацию нужно задавать явно в каждом защищённом обработчике. Не считайте проверку enabled заменой аутентификации.

Путь `/extensions/<id>/assets/...` зарезервирован для статических файлов расширения.

## 🌐 Переводы

Разместите файлы в `langs/ru.json` и `langs/en.json`. Namespace перевода:

`extension.<id>.<source string>`

Используйте стабильные исходные строки и одинаковые ключи между языковыми файлами.

## 🖥️ Важное для frontend

- Не предполагайте, что DOM-элемент существует на каждой странице: проверяйте наличие перед инициализацией.
- Снимайте обработчики/избегайте повторной регистрации, если код может инициализироваться повторно.
- Проверяйте `camera_id` события перед заполнением полей конкретной камеры.
- Считайте payload событий недоверенными данными и вставляйте текст через `textContent`, а не через небезопасный HTML.


---

## 📚 Дополнительная документация

- [Основное руководство](../extensions_ru.md)
- [Версия на другом языке](ui.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
