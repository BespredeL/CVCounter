# Манифест расширения

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](manifest.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](manifest_ru.md) · [🇬🇧 English version](manifest.md)

## 📚 Содержание

- [Обязательные поля](#обязательные-поля)
- [Свойства верхнего уровня](#свойства-верхнего-уровня)
- [Contributes](#contributes)
- [Entrypoint](#entrypoint)
- [Возможности (capabilities)](#возможности-capabilities)
- [Режимы выполнения](#режимы-выполнения)
- [Assets](#assets)
- [UI-компоненты](#ui-компоненты)
- [Маршруты](#маршруты)
- [События](#события)
- [Обнаружение](#обнаружение)

---

Манифест — это файл `manifest.json`. Реестр читает его при обнаружении, не импортируя Python-код расширения. Некорректные манифесты отклоняются, расширение не регистрируется.

Полный минимальный пример см. в [руководстве разработчика](../extensions_ru.md#3-быстрый-старт-первое-расширение).

## 🖥️ Обязательные поля

| Поле | Тип | Проверка / назначение |
|---|---|---|
| `id` | string | `^[a-z][a-z0-9_]{1,63}$`; уникален среди найденных расширений. |
| `name` | string | Непустая строка после обрезки пробелов. |
| `version` | string | Непустая строка после обрезки пробелов. |
| `entrypoint` | string | `python.module:Factory`; модуль и атрибут из букв, цифр и подчёркиваний. |

## 📌 Свойства верхнего уровня

| Поле | Тип | По умолчанию | Описание |
|---|---|---|---|
| `description` | string | `""` | Короткое описание. |
| `author` | string | `""` | Автор. |
| `execution` | enum | `auto` | `auto`, `process` или `thread`. |
| `frame_delivery` | enum | `latest` | `latest` или `all`. |
| `dependencies` | object | `{}` | Зарезервированные метаданные. |
| `contributes` | object | обязателен | Объявления интеграций (`settings`, `counter_fields`, `routes`, `ui`, `assets`, `events`, `capabilities`). |

Неизвестные ключи верхнего уровня и неизвестные ключи `contributes` отклоняются. Поля версии манифеста нет.

## 📂 Contributes

```json
{
  "id": "example",
  "name": "Example",
  "version": "1.0.0",
  "entrypoint": "extensions.example.extension:Example",
  "contributes": {
    "capabilities": ["frame_consumer", "storage", "events:subscribe"],
    "settings": {
      "tabs": [{ "id": "example_tab", "title": "General" }],
      "fields": []
    },
    "counter_fields": [],
    "routes": "extensions.example.routes:bp",
    "assets": {
      "css": ["assets/css/example.css"],
      "js": ["assets/js/example.js"]
    },
    "ui": {
      "components": [
        {
          "id": "status",
          "template": "components/status.html",
          "placement": "counter.sidebar.top"
        }
      ]
    },
    "events": {
      "publishes": ["extension.example.ready"],
      "subscribes": ["counter.*", "camera.stopped"]
    }
  }
}
```

Поддерживаемые ключи `contributes`:

| Ключ | Назначение |
|---|---|
| `capabilities` | Объявленные возможности интеграции. |
| `settings` | Вкладки, поля и, при желании, `counter_fields`. |
| `counter_fields` | Объявления полей формы счётчика (нельзя одновременно указывать внутри `contributes.settings`). |
| `routes` | Ссылка на Blueprint или фабрику маршрутов. |
| `assets` | Списки разрешённых CSS и JS. |
| `ui` | Jinja-компоненты и их размещение/слот. |
| `events` | Декларативный контракт событий `publishes` / `subscribes`. |

## 📌 Entrypoint

Формат:

```text
python.package.module:FactoryName
```

Фабрика должна вызываться без обязательных аргументов и возвращать объект воркера. Воркер должен реализовывать `run(stop_event, emit)`. См. [Runtime API](runtime_ru.md).

## 🔄 Возможности (capabilities)

Возможности — дисциплина и защита от ошибок для доверенного кода расширений, а не песочница.

Возможности работы с кадрами (любая из них включает подписку FrameBroker):

- `frame_consumer`
- `video_processor`
- `detection`
- `recognition`

Возможности Host API:

- `storage` — разрешает `host.storage_get/set/delete` в `data_dir` расширения.
- `events:subscribe` — разрешает `host.subscribe(...)` для получения событий EventBus в воркере.

Неизвестные ядру строки возможностей сами по себе не включают интеграции. Вызов метода Host API без объявленной возможности отклоняется.

## 📌 Режимы выполнения

- `process`: отдельный процесс через multiprocessing spawn.
- `thread`: daemon-поток внутри процесса приложения.
- `auto`: сейчас выбирает `process`.

Отдельный процесс изолирует сбои выполнения; это не песочница безопасности.

## 🖥️ Assets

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

Допускаются только ключи `css` и `js`. Пути должны начинаться с `assets/`, не содержать `.`, `..` и пустых сегментов и иметь соответствующее расширение файла. Дубликаты внутри типа удаляются.

## 🖥️ UI-компоненты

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

- `id`: уникален внутри расширения; `^[a-z][a-z0-9_-]{1,63}$`.
- `template`: относительный HTML-путь без `..`, `.`, пустых сегментов и обратных слэшей.
- `placement`: одно из глобальных размещений (`head`, `body_start`, `before_content`, `after_content`, `body_end`) или именованный слот (`page.header.actions`, `dashboard.before_cards`, `dashboard.after_cards`, `counter.sidebar.top`, `counter.sidebar.bottom`, `counter.settings.top`, `counter.settings.bottom`, `settings.before_tabs`, `settings.after_tabs`).

См. [Интерфейс и интеграции](ui_ru.md) для шаблонов, слотов и JavaScript SDK.

## 🔌 Маршруты

```json
{
  "contributes": {
    "routes": "extensions.example.routes:bp"
  }
}
```

Значение использует синтаксис `python.module:Attribute`. Атрибут должен быть Flask Blueprint или фабрикой, возвращающей Blueprint.

## 📡 События

Расширения могут объявить контракт событий в `contributes.events`:

```json
{
  "contributes": {
    "events": {
      "publishes": ["extension.example.plate_recognized"],
      "subscribes": ["counter.*", "camera.stopped"]
    }
  }
}
```

- `publishes`: имена событий через точку; шаблоны с `*` запрещены.
- `subscribes`: имена событий через точку; допускается завершающий шаблон `.*` (например `counter.*`).

События, которые воркер отправляет через `emit({"type": "ready"})`, публикуются в EventBus как `extension.<extension_id>.ready`. Каталог основных событий и подписки Host API см. в [Runtime API](runtime_ru.md#-события-и-host-api).

## 🔎 Обнаружение

Локальные расширения находятся в `extensions/<id>/manifest.json`; имя папки должно совпадать с ID из манифеста.

Установленные Python-дистрибутивы используют группу entry-points `cvcounter.extensions` и должны содержать `cvcounter_extension.json` в корне дистрибутива. Имя entry-point должно совпадать с ID манифеста.

Изменения манифеста требуют перезапуска приложения или повторного обнаружения каталога расширений после добавления нового расширения.

---

## 📚 Дополнительная документация

- [Оглавление документации](README_ru.md)
- [Версия на другом языке](manifest.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
