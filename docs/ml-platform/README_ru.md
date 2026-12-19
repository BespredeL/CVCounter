# ML Platform CVCounter

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-ML--Platform-458a7b.svg)](README.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](README.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](README_ru.md) · [🇬🇧 English version](README.md)

## 📚 Содержание

ML Platform объединяет подсистемы CVCounter, отвечающие за подготовку данных, обучение моделей и выполнение инференса. У каждого движка своя зона ответственности и собственные контракты интеграции.

| Компонент | Назначение | Документация |
|---|---|---|
| **Detection Engine** | Загрузка моделей и выполнение инференса с использованием поддерживаемых архитектур и runtime-бэкендов. | [Detection Engine](detection_ru.md) |
| **Training Engine** | Обучение и дообучение моделей через доступные провайдеры с последующим экспортом поддерживаемых артефактов. | [Training Engine](training_ru.md) |
| **Dataset Engine** | Создание, проверка, разделение и конвертация датасетов для поддерживаемых сценариев. | [Dataset Engine](datasets_ru.md) |

## 🚀 С чего начать

Если вы впервые знакомитесь с платформой, начните с [обзора мультиархитектурной платформы](../multi_architecture_guide_ru.md). В нём объясняется взаимодействие трёх движков и приведены примеры быстрого запуска инференса и обучения.

Для полного сквозного сценария используйте руководство [Практическое обучение: от видео до инференса](practical-training_ru.md).

## 🧩 Расширение платформы

В руководстве [Интеграция собственной архитектуры](custom-architecture_ru.md) описано создание inference adapter и training provider, а также текущие ограничения реестров.

> **Важно:** inference adapters и training providers используют разные механизмы интеграции. Собственный detector сейчас можно зарегистрировать через `register_detector()`. Training providers загружаются из статического реестра ядра.

## 📖 Руководства

| Документ | Что описано |
|---|---|
| [Detection Engine](detection_ru.md) | Архитектуры моделей, загрузка, inference backends, контракты результатов и настройка ONNX. |
| [Training Engine](training_ru.md) | Возможности провайдеров, подготовка входных данных, обучение, fine-tuning и экспорт. |
| [Dataset Engine](datasets_ru.md) | Структура датасетов, проверка качества, разделение последовательностей и конвертация форматов. |
| [Практическое обучение](practical-training_ru.md) | Полный путь от исходного видео и разметки до обучения и инференса на камере. |
| [Интеграция собственной архитектуры](custom-architecture_ru.md) | Реализация и подключение собственных inference adapters и training providers. |

---

[Обзор мультиархитектурной платформы](../multi_architecture_guide_ru.md) · [Главная документации](../README_ru.md) · [Репозиторий CVCounter](https://github.com/BespredeL/CVCounter)
