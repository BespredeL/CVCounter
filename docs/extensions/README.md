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
| [Practical examples](examples.md) | Five ready-to-adapt scenarios: worker, frames, settings, full UI, and a webhook extension. |
| [Manifest](manifest.md) | Complete manifest properties, capabilities, and constraints. |
| [Settings and field schema](settings.md) | Tabs, field types (including `secret`, `json`, `list`), scopes, values, and counter-form fields (`persist: "ui"` / `"event"`). |
| [Runtime API](runtime.md) | Workers, lifecycle, ExtensionContext, Host API (`context.host`), frames, queues, core events, and host subscriptions. |
| [UI and integrations](ui.md) | CSS, JavaScript SDK, Jinja templates, named UI slots, HTTP routes, and translations. |

## 🧩 Reference implementations

- [extensions/license_plate/](../../extensions/license_plate/) — bundled extension demonstrating workers, settings, frame delivery, events, counter fields, frontend assets, templates, and HTTP routes.
- [examples/extensions/webhook_demo/](../examples/extensions/webhook_demo/) — example extension: `contributes` manifest, Host API config/storage/logs, core event subscriptions, `secret`/`json`/`list` settings, a named UI slot, and the JavaScript SDK.

## 📌 Documentation scope

These documents describe the single extension manifest format: all integration points are declared under `contributes`.

Extensions are trusted code; process execution is not a sandbox.

[Русская документация](README_ru.md)


---

## 📚 Related documentation

- [Documentation home](../README.md)
- [Other language version](README_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
