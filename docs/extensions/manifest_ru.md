# Манифест расширения

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](manifest.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](manifest_ru.md) · [🇬🇧 English version](manifest.md)

Манифест — JSON-файл `manifest.json`. Реестр читает его при обнаружении расширения, не импортируя Python-код. Ошибки структуры приводят к тому, что расширение не будет зарегистрировано.

Полный минимальный пример находится в [руководстве разработчика](../extensions_ru.md#2-быстрый-старт-первое-расширение).

## 📋 Обязательные поля

| Поле | Тип | Проверка / назначение |
|---|---|---|
| `id` | string | `^[a-z][a-z0-9_]{1,63}$`; уникален среди обнаруженных расширений. |
| `name` | string | Непустая строка после trim. |
| `version` | string | Непустая строка после trim. |
| `entrypoint` | string | Формат `python.module:Factory`; имя модуля и атрибут состоят из букв, цифр и подчёркиваний. |

## 📌 Поля верхнего уровня

| Поле | Тип | По умолчанию | Описание |
|---|---|---|---|
| `api_version` | integer | `1` | Сейчас принимается только API v1. Boolean не является допустимым integer. |
| `description` | string | `""` | Краткое описание. |
| `author` | string | `""` | Автор. |
| `capabilities` | string[] | `[]` | Декларация интеграций. |
| `execution` | enum | `auto` | `auto`, `process`, `thread`. |
| `frame_delivery` | enum | `latest` | `latest` или `all`. |
| `config_schema` | object | `{}` | Зарезервированная/дополнительная схема конфигурации; не путать с UI-настройками. |
| `settings_schema` | object | `{}` | Декларация вкладок, настроек и полей счётчика. |
| `assets` | object | `{}` | Списки CSS и JS. |
| `ui` | object | `{}` | UI-компоненты. |
| `routes` | string | отсутствует | Blueprint или фабрика маршрутов. |

## 🔌 Точка входа

Формат:

```text
python.package.module:FactoryName
```

Factory должна вызываться без обязательных аргументов и возвращать worker-объект. Worker обязан реализовать `run(stop_event, emit)`. Подробнее — [Runtime API](runtime_ru.md).

## 🔌 Capabilities для кадров

Любая из следующих capability включает подписку на FrameBroker:

- `frame_consumer`
- `video_processor`
- `detection`
- `recognition`

Строки capabilities, не распознаваемые текущим ядром, не включают автоматическую интеграцию сами по себе.

## 🔌 Режим исполнения

- `process`: отдельный процесс с multiprocessing spawn.
- `thread`: daemon-поток внутри процесса приложения.
- `auto`: в текущей реализации разрешается в `process`.

Отдельный процесс — мера изоляции отказов, а не security sandbox.

## 🖥️ Assets

```json
{
  "assets": {
    "css": ["assets/css/example.css"],
    "js": ["assets/js/example.js"]
  }
}
```

Разрешены только ключи `css` и `js`. Путь должен начинаться с `assets/`, не содержать сегментов `.`, `..` или пустых сегментов и иметь правильное расширение файла. Повторяющиеся пути одного типа удаляются.

## 🖥️ UI components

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

- `id`: уникальный в пределах расширения, соответствует `^[a-z][a-z0-9_-]{1,63}$`.
- `template`: относительный HTML-путь без `..`, `.`, пустых сегментов и обратных слешей.
- `placement`: одно из `head`, `body_start`, `before_content`, `after_content`, `body_end`.

## 🔌 Routes

```json
{
  "routes": "extensions.example.routes:bp"
}
```

Допустим формат `python.module:Attribute`. Атрибут должен быть Flask Blueprint или фабрикой, возвращающей Blueprint.

## 🔌 Обнаружение

Локальные расширения: `extensions/<id>/manifest.json`; имя каталога должно совпадать с `id`.

Установленные Python-дистрибутивы: entry point group `cvcounter.extensions`; в корне дистрибутива должен находиться `cvcounter_extension.json`. Имя entry point должно совпадать с ID манифеста.

Изменения манифеста требуют перезапуска приложения.


---

## 📚 Дополнительная документация

- [Оглавление документации](README_ru.md)
- [Версия на другом языке](manifest.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
