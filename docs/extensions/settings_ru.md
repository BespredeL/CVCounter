# Настройки расширения и схема полей

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](settings.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](settings_ru.md) · [🇬🇧 English version](settings.md)

Настройки объявляются в `settings_schema` манифеста. Ядро проверяет декларацию и строит UI. Worker получает готовые значения через `ExtensionContext`.

## 📋 Структура

```json
{
  "settings_schema": {
    "tabs": [],
    "fields": [],
    "counter_fields": []
  }
}
```

Это три разных механизма:

- `tabs` — вкладки глобальной страницы настроек расширения.
- `fields` — значения конфигурации, которые ядро сохраняет и передаёт worker.
- `counter_fields` — текстовые поля формы счётчика, которые заполняются событиями.

## 📋 Scope: где хранится значение

| Scope | Назначение | Путь конфигурации |
|---|---|---|
| `extension` | Общее для всего расширения | `extensions.<id>.settings.<key>` |
| `camera_default` | Значение по умолчанию для камер | `detection_default.extensions.<id>.<key>` |
| `camera` | Переопределение для конкретной камеры | `detections.<camera_id>.extensions.<id>.<key>` |

Для полей scope `extension` вкладка должна быть встроенной или объявленной расширением. Для `camera` обязательно `tab: "camera"`; для `camera_default` — `tab: "camera_default"`.

Камерные значения вычисляются как defaults, поверх которых накладываются значения конкретной камеры. Камерное значение имеет приоритет.

## 📋 Вкладки

```json
{
  "id": "detector",
  "title": "Detector",
  "description": "Model and inference settings"
}
```

ID: 2–48 символов, начинается со строчной латинской буквы, далее строчные буквы, цифры или подчёркивание. Заголовок обязателен (до 80 символов), описание необязательно (до 240).

## 📋 Типы полей

| Тип | UI | Значение |
|---|---|---|
| `text` | Однострочный ввод | Строка |
| `textarea` | Многострочный ввод | Строка |
| `number` | Числовой ввод | Число |
| `integer` | Целочисленный ввод | Целое число |
| `range` | Ползунок | Число |
| `checkbox` | Переключатель | Boolean |
| `select` | Выпадающий список | Одна из строк `options` |
| `camera` | Текстовое поле с подсказками камер | ID настроенной камеры, произвольный источник или пустая строка |
| `zone` | Редактор полигона | Нормализованные координаты зоны |

Для `select` обязателен непустой массив строк `options`. Поле `camera` со scope `camera` отображается как текстовое поле со списком подсказок из настроенных ID камер (кроме самой камеры-владельца), поэтому принимает как один из этих ID, так и произвольный внешний источник. Если значение совпадает с ID другой настроенной камеры, она добавляется в подписку на кадры и список связанных источников; остальные значения передаются расширению как есть. Для `number`, `integer`, `range` допустимы числовые `min`, `max`, `step`; `step` должен быть больше нуля. `min` не может превышать `max`.

## 📌 Поля field

| Поле | Обязательно | Ограничения |
|---|---:|---|
| `key` | Да | `^[a-z][a-z0-9_]{0,63}$` |
| `label` | Да | Непустая строка, максимум 100 символов |
| `type` | Нет | По умолчанию `text` |
| `scope` | Нет | По умолчанию `extension` |
| `tab` | Нет | По умолчанию `general` |
| `default` | Нет | Значение по умолчанию |
| `help` | Нет | Подсказка, максимум 240 символов |
| `group` | Нет | Группа, максимум 80 символов |
| `options` | Для select | Непустой массив строк |
| `min`, `max`, `step` | Нет | Только для числовых типов |
| `editor_endpoint` | Нет | Только для `zone`; имя endpoint собственного редактора |

Уникальность проверяется для пары `(scope, key)`. Поэтому ключ может повторяться в разных scope, но не внутри одного scope.

### Важные ограничения текущей реализации

- `required` сохраняется в нормализованной схеме, но не используется как проверка непустого значения.
- `default` включается в runtime-настройки, если он не равен `null`; тип и соответствие `options` не проверяются полноценным валидатором JSON Schema.
- Числовые границы проверяются как числа, но не гарантируют, что сохранённое значение поля находится в этих границах.
- `editor_endpoint` принимается только у поля `zone`; наличие и безопасность endpoint должны обеспечиваться самим расширением.

## 📌 Полный пример

```json
{
  "settings_schema": {
    "tabs": [
      {
        "id": "detector",
        "title": "Detector",
        "description": "Inference parameters"
      }
    ],
    "fields": [
      {
        "key": "device",
        "label": "Device",
        "type": "select",
        "scope": "extension",
        "tab": "detector",
        "default": "cpu",
        "options": ["cpu", "cuda", "auto"]
      },
      {
        "key": "confidence",
        "label": "Confidence threshold",
        "type": "number",
        "scope": "extension",
        "tab": "detector",
        "default": 0.5,
        "min": 0,
        "max": 1,
        "step": 0.01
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
        "key": "min_width",
        "label": "Minimum object width",
        "type": "integer",
        "scope": "camera",
        "tab": "camera",
        "default": 40,
        "min": 1,
        "max": 2000
      }
    ]
  }
}
```

## 🎯 counter_fields — поля формы счётчика

```json
{
  "settings_schema": {
    "counter_fields": [
      {
        "key": "plate",
        "label": "License plate",
        "event": "license_plate_recognized",
        "source": "plate",
        "template": "components/plate_field.html"
      }
    ]
  }
}
```

| Свойство | Назначение |
|---|---|
| `key` | Имя поля; максимум 48 символов, буквы/цифры/подчёркивание. |
| `label` | Подпись. |
| `event` | Имя события; префикс `extension.` добавляется автоматически, если его нет. |
| `source` | Ключ значения в payload; по умолчанию равен `key`. |
| `template` | Необязательный относительный HTML-путь внутри `templates/`. |

**Текущая проверка `counter_fields`:** эта часть схемы не проходит через `ExtensionSettingsRegistry`. Менеджер при построении полей пропускает декларации, если `key`, `event`, `source` или `label` не являются непустыми строками; `source` по умолчанию равен `key`, `label` — `key`. Ключ ограничен 48 символами и после удаления `_` должен состоять из букв/цифр. Неизвестные свойства игнорируются. В частности, `type` из примера манифеста не определяет тип контр-поля — сейчас он всегда `text`.

Ядро формирует для этих деклараций только текстовые поля. Поле появляется, когда расширение включено и для камеры активирован его камерный флаг `enabled`.

Значение берётся из `payload.field_values[source]`, если оно есть, иначе из `payload[source]`. Событие должно содержать `camera_id`.

## 🔄 Чтение настроек в worker

```python
def initialize(self, context):
    self.device = context.config.get("device", "cpu")
    self.confidence = float(context.config.get("confidence", 0.5))

    for camera_id, camera in context.camera_settings.items():
        if camera.get("enabled", False):
            threshold = camera.get("min_width", 40)
```

Изменение настроек работающего worker может привести к автоматическому перезапуску, чтобы передать ему новый контекст.


---

## 📚 Дополнительная документация

- [Основное руководство](../extensions_ru.md)
- [Версия на другом языке](settings.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
