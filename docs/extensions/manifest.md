# Extension manifest

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](manifest_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](manifest.md) · [🇷🇺 Русская версия](manifest_ru.md)

## 📚 Table of Contents

- [Required fields](#required-fields)
- [Top-level properties](#top-level-properties)
- [Entrypoint](#entrypoint)
- [Frame capabilities](#frame-capabilities)
- [Execution modes](#execution-modes)
- [Assets](#assets)
- [UI components](#ui-components)
- [Routes](#routes)
- [Discovery](#discovery)

---



The manifest is a `manifest.json` file. The registry reads it during discovery without importing extension Python code. Invalid manifests are rejected and the extension is not registered.

See the [developer guide](../extensions.md#2-quick-start-create-your-first-extension) for a complete minimal example.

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
| `api_version` | integer | `1` | Only API v1 is currently accepted. A boolean is not a valid integer. |
| `description` | string | `""` | Short description. |
| `author` | string | `""` | Author. |
| `capabilities` | string[] | `[]` | Declared integrations. |
| `execution` | enum | `auto` | `auto`, `process`, or `thread`. |
| `frame_delivery` | enum | `latest` | `latest` or `all`. |
| `config_schema` | object | `{}` | Reserved/additional configuration schema; do not confuse it with UI settings. |
| `settings_schema` | object | `{}` | Tabs, settings, and counter-field declarations. |
| `assets` | object | `{}` | CSS and JS allow-lists. |
| `ui` | object | `{}` | UI components. |
| `routes` | string | omitted | Blueprint or route factory. |

## 📌 Entrypoint

Format:

```text
python.package.module:FactoryName
```

The factory must be callable without required arguments and return a worker object. The worker must implement `run(stop_event, emit)`. See the [Runtime API](runtime.md).

## 🔄 Frame capabilities

Any of the following capabilities enables a FrameBroker subscription:

- `frame_consumer`
- `video_processor`
- `detection`
- `recognition`

Capability strings not recognized by the current core do not automatically enable an integration.

## 📌 Execution modes

- `process`: a separate process using multiprocessing spawn.
- `thread`: a daemon thread inside the application process.
- `auto`: currently resolves to `process`.

A separate process isolates execution failures; it is not a security sandbox.

## 🖥️ Assets

```json
{
  "assets": {
    "css": ["assets/css/example.css"],
    "js": ["assets/js/example.js"]
  }
}
```

Only `css` and `js` keys are accepted. Paths must start with `assets/`, contain no `.`, `..`, or empty path segments, and use the matching file extension. Duplicate paths within a type are removed.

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

- `id`: unique within the extension; matches `^[a-z][a-z0-9_-]{1,63}$`.
- `template`: relative HTML path without `..`, `.`, empty segments, or backslashes.
- `placement`: one of `head`, `body_start`, `before_content`, `after_content`, or `body_end`.

## 🔌 Routes

```json
{
  "routes": "extensions.example.routes:bp"
}
```

The value uses `python.module:Attribute` syntax. The attribute must be a Flask Blueprint or a factory returning one.

## 🔎 Discovery

Local extensions live at `extensions/<id>/manifest.json`; the folder name must match the manifest ID.

Installed Python distributions use the `cvcounter.extensions` entry-point group and must include `cvcounter_extension.json` in the distribution root. The entry-point name must match the manifest ID.

Manifest changes require an application restart.


---

## 📚 Related documentation

- [Documentation home](README.md)
- [Other language version](manifest_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
