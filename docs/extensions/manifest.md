# Extension manifest

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](manifest_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](manifest.md) · [🇷🇺 Русская версия](manifest_ru.md)

## 📚 Table of Contents

- [Required fields](#required-fields)
- [Top-level properties](#top-level-properties)
- [Contributes](#contributes)
- [Entrypoint](#entrypoint)
- [Capabilities](#capabilities)
- [Execution modes](#execution-modes)
- [Assets](#assets)
- [UI components](#ui-components)
- [Routes](#routes)
- [Events](#events)
- [Discovery](#discovery)

---

The manifest is a `manifest.json` file. The registry reads it during discovery without importing extension Python code. Invalid manifests are rejected and the extension is not registered.

See the [developer guide](../extensions.md#3-quick-start-your-first-extension) for a complete minimal example.

## 🖥️ Required fields

| Field | Type | Validation / purpose |
|---|---|---|
| `id` | string | `^[a-z][a-z0-9_]{1,63}$`; unique among discovered extensions. |
| `name` | string | Non-empty after trimming. |
| `version` | string | Non-empty after trimming. |
| `entrypoint` | string | `python.module:Factory`; module and attribute use letters, digits, and underscores. |

## 📌 Top-level properties

| Field | Type | Default | Description |
|---|---|---|---|
| `description` | string | `""` | Short description. |
| `author` | string | `""` | Author. |
| `execution` | enum | `auto` | `auto`, `process`, or `thread`. |
| `frame_delivery` | enum | `latest` | `latest` or `all`. |
| `dependencies` | object | `{}` | Reserved metadata. |
| `contributes` | object | required | Integration declarations (`settings`, `counter_fields`, `routes`, `ui`, `assets`, `events`, `capabilities`). |

Unknown top-level keys and unknown `contributes` keys are rejected. There is no manifest version field.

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

Supported `contributes` keys:

| Key | Purpose |
|---|---|
| `capabilities` | Declared integration capabilities. |
| `settings` | Tabs, fields, and optionally `counter_fields`. |
| `counter_fields` | Counter form field declarations (cannot also be placed inside `contributes.settings`). |
| `routes` | Blueprint or route factory reference. |
| `assets` | CSS and JS allow-lists. |
| `ui` | Jinja UI components and their placement/slot. |
| `events` | Declarative `publishes` / `subscribes` event contract. |

## 📌 Entrypoint

Format:

```text
python.package.module:FactoryName
```

The factory must be callable without required arguments and return a worker object. The worker must implement `run(stop_event, emit)`. See the [Runtime API](runtime.md).

## 🔄 Capabilities

Capabilities are guardrails for trusted extension code, not a sandbox.

Frame capabilities (any of these enables a FrameBroker subscription):

- `frame_consumer`
- `video_processor`
- `detection`
- `recognition`

Host API capabilities:

- `storage` — allows `host.storage_get/set/delete` under the extension's own `data_dir`.
- `events:subscribe` — allows `host.subscribe(...)` to receive EventBus events in the worker.

Capability strings not recognized by the current core do not automatically enable an integration. Host methods reject calls when the required capability is not declared.

## 📌 Execution modes

- `process`: a separate process using multiprocessing spawn.
- `thread`: a daemon thread inside the application process.
- `auto`: currently resolves to `process`.

A separate process isolates execution failures; it is not a security sandbox.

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

Only `css` and `js` keys are accepted. Paths must start with `assets/`, contain no `.`, `..`, or empty path segments, and use the matching file extension. Duplicate paths within a type are removed.

## 🖥️ UI components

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

- `id`: unique within the extension; matches `^[a-z][a-z0-9_-]{1,63}$`.
- `template`: relative HTML path without `..`, `.`, empty segments, or backslashes.
- `placement`: one of the global placements (`head`, `body_start`, `before_content`, `after_content`, `body_end`) or a named slot (`page.header.actions`, `dashboard.before_cards`, `dashboard.after_cards`, `counter.sidebar.top`, `counter.sidebar.bottom`, `counter.settings.top`, `counter.settings.bottom`, `settings.before_tabs`, `settings.after_tabs`).

See [UI and integrations](ui.md) for templates, slots, and the JavaScript SDK.

## 🔌 Routes

```json
{
  "contributes": {
    "routes": "extensions.example.routes:bp"
  }
}
```

The value uses `python.module:Attribute` syntax. The attribute must be a Flask Blueprint or a factory returning one.

## 📡 Events

Extensions can declare their event contract under `contributes.events`:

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

- `publishes`: dot-separated event names; wildcards are not allowed.
- `subscribes`: dot-separated event names; a trailing `.*` wildcard is allowed (for example `counter.*`).

Worker `emit({"type": "ready"})` events are published on EventBus as `extension.<extension_id>.ready`. See [Runtime API](runtime.md#-events-and-host-api) for the core event catalog and Host API subscriptions.

## 🔎 Discovery

Local extensions live at `extensions/<id>/manifest.json`; the folder name must match the manifest ID.

Installed Python distributions use the `cvcounter.extensions` entry-point group and must include `cvcounter_extension.json` in the distribution root. The entry-point name must match the manifest ID.

Manifest changes require an application restart, or re-discovery of the extensions directory after adding a new extension.

---

## 📚 Related documentation

- [Documentation home](README.md)
- [Other language version](manifest_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
