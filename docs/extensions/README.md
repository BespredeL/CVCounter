# CVCounter Extension Documentation

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](README_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](README.md) · [🇷🇺 Русская версия](README_ru.md)

Choose a document based on the task. If you are creating an extension for the first time, start with the developer guide.

## 📚 Documents

| Document | What it covers |
|---|---|
| [Developer guide](../extensions.md) | Step-by-step creation of your first extension, installation, startup, and troubleshooting. |
| [Practical examples](examples.md) | Four ready-to-adapt scenarios: worker, frames, settings, and full UI. |
| [Manifest](manifest.md) | Complete manifest properties, capabilities, and constraints. |
| [Settings and field schema](settings.md) | Tabs, field types, scopes, values, and counter-form fields. |
| [Runtime API](runtime.md) | Workers, lifecycle, ExtensionContext, frames, queues, and events. |
| [UI and integrations](ui.md) | CSS, JavaScript, Jinja templates, HTTP routes, and translations. |

## 📌 Reference implementation

The bundled [extensions/license_plate/](../../extensions/license_plate/) extension demonstrates workers, settings, frame delivery, events, counter fields, frontend assets, templates, and HTTP routes working together.

## 📚 Documentation version

These documents describe Extension API **v1** as implemented in the current CVCounter code. Extensions are trusted Python code; running in a separate process is not a sandbox.

[Русская документация](README_ru.md)


---

## 📚 Related documentation

- [Documentation home](../README.md)
- [Other language version](README_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
