# Документация расширений CVCounter

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](README.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](README_ru.md) · [🇬🇧 English version](README.md)

Выберите документ в зависимости от задачи. Если вы создаёте расширение впервые, начните с руководства разработчика.

## 📚 Документы

| Документ | Для чего нужен |
|---|---|
| [Руководство разработчика](../extensions_ru.md) | Пошаговое создание первого расширения, установка, запуск и отладка. |
| [Практические примеры](examples_ru.md) | Пять готовых сценариев: worker, кадры, настройки, полный UI и расширение с webhook. |
| [Манифест](manifest_ru.md) | Полный перечень полей манифеста, возможностей и ограничений. |
| [Настройки и схема полей](settings_ru.md) | Вкладки, типы полей (`secret`, `json`, `list`), области действия, значения и поля формы счётчика (`persist: "ui"` / `"event"`). |
| [Runtime API](runtime_ru.md) | Worker, жизненный цикл, ExtensionContext, Host API (`context.host`), кадры, очереди, основные события и подписки. |
| [Интерфейс и интеграции](ui_ru.md) | CSS, JavaScript SDK, Jinja-шаблоны, именованные UI-слоты, HTTP-маршруты и переводы. |

## 🧩 Эталонные реализации

- [extensions/license_plate/](../../extensions/license_plate/) — встроенное расширение: worker, настройки, видеокадры, события, поля счётчика, frontend-ресурсы, шаблоны и HTTP-маршруты.
- [examples/extensions/webhook_demo/](../examples/extensions/webhook_demo/) — пример расширения: манифест с `contributes`, Host API для конфигурации/хранилища/логов, подписка на основные события, настройки `secret`/`json`/`list`, именованный UI-слот и JavaScript SDK.

## 📌 Область документации

Документы описывают единый формат манифеста расширения: все точки интеграции объявляются внутри `contributes`.

Расширения — доверенный код; запуск в отдельном процессе не является песочницей.

[English documentation](README.md)


---

## 📚 Дополнительная документация

- [Оглавление документации](../README_ru.md)
- [Версия на другом языке](README.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
