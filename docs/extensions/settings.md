# Extension settings and field schema

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](settings_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](settings.md) · [🇷🇺 Русская версия](settings_ru.md)

Settings are declared in the manifest's `settings_schema`. The core validates the declaration and renders the UI. Workers receive resolved values through `ExtensionContext`.

## 📌 Structure

```json
{
  "settings_schema": {
    "tabs": [],
    "fields": [],
    "counter_fields": []
  }
}
```

These are three separate mechanisms:

- `tabs` — tabs on the extension's global settings page.
- `fields` — configuration values persisted by the core and passed to the worker.
- `counter_fields` — text inputs on the counter form, populated by events.

## 📌 Scopes and storage

| Scope | Purpose | Configuration path |
|---|---|---|
| `extension` | Shared by the extension | `extensions.<id>.settings.<key>` |
| `camera_default` | Default value for cameras | `detection_default.extensions.<id>.<key>` |
| `camera` | Override for one camera | `detections.<camera_id>.extensions.<id>.<key>` |

For `extension` fields, `tab` must reference a built-in tab or one declared by the extension. For `camera`, use `tab: "camera"`; for `camera_default`, use `tab: "camera_default"`.

Camera values are resolved by applying defaults first and then per-camera overrides. Per-camera values win.

## 📌 Tabs

```json
{
  "id": "detector",
  "title": "Detector",
  "description": "Model and inference settings"
}
```

The ID is 2–48 characters, starts with a lowercase Latin letter, and continues with lowercase letters, digits, or underscores. The title is required (up to 80 characters); description is optional (up to 240).

## 📌 Field types

| Type | UI | Value |
|---|---|---|
| `text` | Single-line input | String |
| `textarea` | Multi-line input | String |
| `number` | Numeric input | Number |
| `integer` | Integer input | Integer |
| `range` | Slider | Number |
| `checkbox` | Toggle | Boolean |
| `select` | Dropdown | One of the `options` strings |
| `camera` | Text input with camera suggestions | A configured camera ID, custom source string, or empty string |
| `zone` | Polygon editor | Normalized zone coordinates |

A `select` requires a non-empty string array `options`. A camera-scoped `camera` field renders a text input with a datalist of configured camera IDs (excluding the owning camera), so it accepts either one of those IDs or a free-form external source. When the value matches another configured camera ID, that camera is added to the frame subscription and linked frame source; other values are passed to the extension as-is. The numeric types accept numeric `min`, `max`, and `step`; `step` must be positive and `min` cannot exceed `max`.

## 📌 Field properties

| Property | Required | Constraints |
|---|---:|---|
| `key` | Yes | `^[a-z][a-z0-9_]{0,63}$` |
| `label` | Yes | Non-empty string, max 100 characters |
| `type` | No | Defaults to `text` |
| `scope` | No | Defaults to `extension` |
| `tab` | No | Defaults to `general` |
| `default` | No | Default value |
| `help` | No | Help text, max 240 characters |
| `group` | No | Group name, max 80 characters |
| `options` | For select | Non-empty string array |
| `min`, `max`, `step` | No | Numeric types only |
| `editor_endpoint` | No | Only for `zone`; name of a custom editor endpoint |

Uniqueness is checked for the pair `(scope, key)`. A key can therefore be reused in different scopes, but not twice within one scope.

### Current implementation limitations

- `required` is retained in the normalized schema but is not enforced as a non-empty value constraint.
- `default` is applied to runtime settings when it is not `null`; there is no full JSON Schema validator for default types or select membership.
- Numeric bounds are validated as numbers, but saved values are not guaranteed to be within those bounds.
- `editor_endpoint` is accepted only for `zone`; the extension itself must provide and secure the endpoint.

## 📌 Complete example

```json
{
  "settings_schema": {
    "tabs": [
      {
        "id": "detector",
        "title": "Detector",
        "description": "Inference parameters"
      }
    ],
    "fields": [
      {
        "key": "device",
        "label": "Device",
        "type": "select",
        "scope": "extension",
        "tab": "detector",
        "default": "cpu",
        "options": ["cpu", "cuda", "auto"]
      },
      {
        "key": "confidence",
        "label": "Confidence threshold",
        "type": "number",
        "scope": "extension",
        "tab": "detector",
        "default": 0.5,
        "min": 0,
        "max": 1,
        "step": 0.01
      },
      {
        "key": "enabled",
        "label": "Enable on new cameras",
        "type": "checkbox",
        "scope": "camera_default",
        "tab": "camera_default",
        "default": false
      },
      {
        "key": "min_width",
        "label": "Minimum object width",
        "type": "integer",
        "scope": "camera",
        "tab": "camera",
        "default": 40,
        "min": 1,
        "max": 2000
      }
    ]
  }
}
```

## counter_fields — counter form inputs

```json
{
  "settings_schema": {
    "counter_fields": [
      {
        "key": "plate",
        "label": "License plate",
        "event": "license_plate_recognized",
        "source": "plate",
        "template": "components/plate_field.html"
      }
    ]
  }
}
```

| Property | Purpose |
|---|---|
| `key` | Field name; max 48 characters, letters/digits/underscores. |
| `label` | Display label. |
| `event` | Event name; `extension.` is prepended if missing. |
| `source` | Payload value key; defaults to `key`. |
| `template` | Optional relative HTML path under `templates/`. |

**Current `counter_fields` validation:** this part of the schema does not pass through `ExtensionSettingsRegistry`. When building fields, the manager skips declarations unless `key`, `event`, `source`, and `label` are non-empty strings; `source` defaults to `key`, and `label` defaults to `key`. The key is limited to 48 characters and, after removing underscores, must be alphanumeric. Unknown properties are ignored. In particular, the manifest's `type` property does not select the counter input type: it is always `text` today.

The core currently creates text inputs only. A field appears when the extension is enabled and its camera-level `enabled` flag is active for that camera.

The value is read from `payload.field_values[source]` when present, otherwise from `payload[source]`. The event must include `camera_id`.

## ⚙️ Reading settings in a worker

```python
def initialize(self, context):
    self.device = context.config.get("device", "cpu")
    self.confidence = float(context.config.get("confidence", 0.5))

    for camera_id, camera in context.camera_settings.items():
        if camera.get("enabled", False):
            threshold = camera.get("min_width", 40)
```

Changing settings can automatically restart a running worker so that it receives a fresh context.


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](settings_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
