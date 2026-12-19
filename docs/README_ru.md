# Документация CVCounter

[🇷🇺 Русская версия](README_ru.md) · [🇬🇧 English version](README.md)

Добро пожаловать в документацию CVCounter. Эта страница — главная точка входа: выберите задачу и переходите сразу к нужному руководству, справочнику или API.

---

## С чего начать

| Что нужно сделать | Документ |
|---|---|
| Познакомиться с системой, её возможностями и общей архитектурой | [Полная документация — Wiki](wiki_ru.md) |
| Установить, настроить и запустить CVCounter | [Wiki: установка и запуск](wiki_ru.md#-установка-и-запуск) |
| Разобраться с настройками и конфигурацией | [Wiki: справочник конфигурации](wiki_ru.md#-полный-справочник-конфигурации-configjson) |
| Начать работать с веб-интерфейсом | [Wiki: веб-интерфейс и режимы работы](wiki_ru.md#-веб-интерфейс-и-режимы-работы) |
| Найти ответы на частые вопросы | [Wiki: FAQ](wiki_ru.md#-часто-задаваемые-вопросы-faq) |

Если вы впервые открыли проект, начните с Wiki. Остальные документы ниже посвящены отдельным подсистемам и задачам.

## Документация для разработчиков

### Платформа машинного обучения (ML Platform)

Документы для тех, кто работает с моделями компьютерного зрения, готовит собственные датасеты или подключает новые архитектуры.

| Задача | Документ |
|---|---|
| Открыть ML Platform и выбрать нужное руководство | [Документация ML Platform](ml-platform/README_ru.md) |
| Понять взаимодействие Detection Engine, Training Engine и Dataset Engine | [Обзор мультиархитектурной платформы](multi_architecture_guide_ru.md) |
| Пройти путь от собственного видео до обученной модели и её подключения к камере | [Практическое обучение: от видео до инференса](ml-platform/practical-training_ru.md) |
| Реализовать собственный inference adapter или training provider | [Интеграция собственной архитектуры](ml-platform/custom-architecture_ru.md) |
| Выбрать архитектуру, загрузить модель и понять формат результата детекции | [Detection Engine](ml-platform/detection_ru.md) |
| Запустить обучение, fine-tuning или экспорт модели | [Training Engine](ml-platform/training_ru.md) |
| Создать, проверить, разделить и конвертировать датасет | [Dataset Engine](ml-platform/datasets_ru.md) |

> **Важно:** inference adapters и training providers — разные механизмы. Сейчас собственный detector можно зарегистрировать через register_detector(), а training provider добавляется через статический реестр ядра. Подробности и ограничения описаны в руководстве по интеграции архитектур.

### Расширения (Extensions)

Документы для разработчиков, которые хотят расширить CVCounter без изменения основного pipeline подсчёта.

| Задача | Документ |
|---|---|
| Быстро начать разработку расширения | [Руководство по разработке расширений](extensions_ru.md) |
| Изучить архитектуру, контракты и все разделы Extension API | [Оглавление документации Extensions](extensions/README_ru.md) |
| Посмотреть готовые примеры от простого worker до расширения с UI | [Практические примеры расширений](extensions/examples_ru.md) |
| Описать расширение в manifest.json | [Манифест расширения](extensions/manifest_ru.md) |
| Разобраться с worker, жизненным циклом и FrameBroker | [Runtime и жизненный цикл](extensions/runtime_ru.md) |
| Добавить настройки расширения | [Настройки расширений](extensions/settings_ru.md) |
| Подключить собственный интерфейс | [UI расширений](extensions/ui_ru.md) |

### API и интеграции

| Задача | Документ |
|---|---|
| Управлять CVCounter из внешних приложений | [REST API v1 (RU)](api_ru.md) · [EN](api.md) |
| Понять формат диагностических событий и отправку телеметрии | [Telemetry API (RU)](telemetry_api_ru.md) · [EN](telemetry_api.md) |

## Справочные материалы

| Документ | Назначение |
|---|---|
| [Wiki (RU)](wiki_ru.md) | Полная документация по системе: архитектура, установка, конфигурация, интерфейс, датасеты, API, расширения и FAQ. |
| [Wiki (EN)](wiki.md) | Англоязычная версия общей документации. |
| [REST API v1 (RU)](api_ru.md) · [EN](api.md) | Endpoints, аутентификация, роли и форматы запросов/ответов. |
| [Telemetry API (RU)](telemetry_api_ru.md) · [EN](telemetry_api.md) | Схема диагностических данных, заголовки и правила отправки. |

## Структура каталога

    docs/
    ├── README.md / README_ru.md       # Главная страница документации
    ├── wiki.md / wiki_ru.md           # Полная Wiki
    ├── api.md / api_ru.md             # REST API v1 (EN / RU)
    ├── telemetry_api.md / telemetry_api_ru.md # Telemetry API (EN / RU)
    ├── extensions.md / extensions_ru.md
    ├── extensions/                    # Документация и примеры Extensions
    ├── multi_architecture_guide.md
    ├── multi_architecture_guide_ru.md
    └── ml-platform/                    # Оглавление ML Platform и руководства по Detection, Training, Dataset

## Ссылки проекта

- [Репозиторий CVCounter](https://github.com/BespredeL/CVCounter)
- [Сайт проекта](https://cvcounter.createdby.ru)
- [Англоязычная документация](README.md)

---

Если вы не уверены, с чего начать, откройте [Wiki](wiki_ru.md) для общего знакомства с проектом или выберите задачу в таблицах выше.
