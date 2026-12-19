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
| [Практические примеры](examples_ru.md) | Четыре готовых сценария: worker, кадры, настройки и полный UI. |
| [Манифест](manifest_ru.md) | Полный перечень полей manifest.json, возможностей и ограничений. |
| [Настройки и схема полей](settings_ru.md) | Вкладки, типы полей, области действия, значения и поля формы счётчика. |
| [Runtime API](runtime_ru.md) | Worker, жизненный цикл, ExtensionContext, кадры, очереди и события. |
| [Интерфейс и интеграции](ui_ru.md) | CSS, JavaScript, Jinja-шаблоны, HTTP-маршруты и переводы. |

## 🧩 Эталонная реализация

Встроенное расширение [extensions/license_plate/](../../extensions/license_plate/) показывает совместное использование worker, настроек, видеокадров, событий, полей счётчика, frontend-ресурсов, шаблонов и HTTP-маршрутов.

## 📌 Версия документации

Документы описывают Extension API **v1** в соответствии с текущей реализацией CVCounter. Расширения — доверенный Python-код; запуск в отдельном процессе не является песочницей.

[English documentation](README.md)


---

## 📚 Дополнительная документация

- [Оглавление документации](../README_ru.md)
- [Версия на другом языке](README.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
