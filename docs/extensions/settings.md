# Extension settings and field schema

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](settings_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](settings.md) · [🇷🇺 Русская версия](settings_ru.md)

Settings are declared in the manifest under `contributes.settings`. The core validates the declaration and renders the UI. Workers receive resolved values through `ExtensionContext.config` and `ExtensionContext.camera_settings`, and can reload them with `host.get_config()`.

## 📌 Structure

```json
{
  "contributes": {
    "settings": {
      "tabs": [],
      "fields": []
    },
    "counter_fields": []
  }
}
```

These are three separate mechanisms:

- `tabs` — sections on the extension's card in **Settings → Extensions**.
- `fields` — configuration values persisted by the core and passed to the worker.
- `counter_fields` — fields on the counter form, populated by extension events.

`counter_fields` may be declared at `contributes.counter_fields` or inside `contributes.settings`; declaring both is an error.

## 📌 Scopes and storage

| Scope | Purpose | Configuration path |
|---|---|---|
| `extension` | Shared by the extension | `extensions.<id>.settings.<key>` |
| `camera_default` | Default value for cameras | `detection_default.extensions.<id>.<key>` |
| `camera` | Override for one camera | `detections.<camera_id>.extensions.<id>.<key>` |

For `extension` fields, `tab` must reference a built-in tab or one declared by the extension. Fields with `tab: "general"` are rendered in the extension card's General section. For `camera`, use `tab: "camera"`; for `camera_default`, use `tab: "camera_default"`.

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

Extension tabs are rendered as sections inside the extension's card in **Settings → Extensions**. Cards are collapsed by default and expand when the header or chevron button is clicked. The card header shows the runtime status and a start/stop control (for administrators); runtime fields (enable toggle, worker scaling, queue size and FPS limit) are shown in the expanded card.

## 📌 Field types

| Type | UI | Stored value |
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
| `secret` | Password input (masked) | String; the stored value is never rendered back into HTML |
| `json` | JSON textarea | Object or list (`dict`/`list`) |
| `list` | Textarea, one item per line | List of strings |

A `select` requires a non-empty string array `options`. A camera-scoped `camera` field renders a text input with a datalist of configured camera IDs (excluding the owning camera), so it accepts either one of those IDs or a free-form external source. When the value matches another configured camera ID, that camera is added to the frame subscription and linked frame source; other values are passed to the extension as-is. The numeric types accept numeric `min`, `max`, and `step`; `step` must be positive and `min` cannot exceed `max`.

### `secret`

- The UI input is always rendered empty; a boolean `has_value` indicator tells the template whether a value is stored.
- Submitting an empty secret field **keeps the previously stored value**.
- Workers still receive the real value in `context.config` / `context.camera_settings` and through `host.get_config()`.
- Do not write secrets into logs, events, or error messages. `host.info()` and `contributes.events` are public contracts.

### `json` and `list`

- `json` accepts a JSON object or array. The settings form parses JSON text before validation; invalid JSON is rejected with a validation error.
- `list` accepts one string per line in the form (empty lines are ignored). A JSON array of strings is also accepted.
- Validation checks that `json` is `dict`/`list` with finite JSON-compatible values, and that `list` is a list of strings.

## 📌 Field properties

| Property | Required | Constraints |
|---|---:|---|
| `key` | Yes | `^[a-z][a-z0-9_]{0,63}$` |
| `label` | Yes | Non-empty string, max 100 characters |
| `type` | No | Defaults to `text` |
| `scope` | No | Defaults to `extension` |
| `tab` | No | Defaults to `general` |
| `default` | No | Default value |
| `required` | No | Boolean; missing key with no default or empty required `secret` fails validation |
| `help` | No | Help text, max 240 characters |
| `group` | No | Group name, max 80 characters |
| `options` | For select | Non-empty string array |
| `min`, `max`, `step` | No | Numeric types only |
| `editor_endpoint` | No | Only for `zone`; name of a custom editor endpoint |

Uniqueness is checked for the pair `(scope, key)`. A key can therefore be reused in different scopes, but not twice within one scope.

Fields with the same `group` are rendered under one full-width group heading in field order. The group text is translated through the extension-local `langs/` files (or global `langs/` as a fallback) using the group name as the key.

Host runtime fields (`enabled`, worker scaling mode, worker count, queue size, and total FPS limit) are generated by the core in `system/extensions/runtime/schema.py` for extensions with frame-consuming capabilities. They are not declared in the manifest and are stored under `extensions.<id>` and `extensions.<id>.frames.*`.

### Validation behavior

- Required fields are validated when the extension is enabled: a missing value with no default is an error, and a required `secret` must be non-empty.
- Numeric bounds are validated on save.
- Values of declared types are validated when settings are saved for enabled extensions.
- Invalid defaults are not rejected at manifest load time; they surface during settings validation.

## 📌 Complete example

Manifest fragment:

```json
{
  "contributes": {
    "settings": {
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
          "key": "api_token",
          "label": "API token",
          "type": "secret",
          "scope": "extension",
          "tab": "detector",
          "required": true
        },
        {
          "key": "headers",
          "label": "HTTP headers",
          "type": "json",
          "scope": "extension",
          "tab": "detector",
          "default": {}
        },
        {
          "key": "endpoints",
          "label": "Endpoints",
          "type": "list",
          "scope": "extension",
          "tab": "detector",
          "default": []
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
}
```

## counter_fields — counter form inputs

```json
{
  "contributes": {
    "counter_fields": [
      {
        "key": "vehicle_plate",
        "label": "License plate",
        "event": "plate_recognized",
        "source": "plate",
        "persist": "event",
        "ttl": 300
      }
    ]
  }
}
```

| Property | Purpose |
|---|---|
| `key` | Field name; max 48 characters, letters/digits/underscores. |
| `label` | Display label; defaults to `key`. |
| `event` | Event name. Resolved as `extension.<extension_id>.<event>`. |
| `source` | Payload value key; defaults to `key`. |
| `persist` | `ui` (default) — editable operator input filled by UI events; `event` — hidden from the form and filled server-side from matching extension events. |
| `ttl` | Seconds (1–86400, default `300`) for `persist: "event"` values captured server-side. |
| `template` | Optional relative HTML path under `templates/` for the operator input. |

Declarations are normalized and validated by the settings registry; invalid declarations produce a settings error for the extension.

For `persist: "ui"`, the core renders a text input (`type` is always `text` today). The field appears when the extension is enabled and its camera-level `enabled` flag is active for that camera. The value is read from `payload.field_values[source]` when present, otherwise from `payload[source]`. Events must include `camera_id`.

For `persist: "event"`:

1. The field is not rendered in the operator form.
2. When the extension emits the declared event with a matching `camera_id`, the core captures the scalar value (`payload.field_values[source]` or `payload[source]`).
3. The captured value is stored per `(extension, field, camera)` for `ttl` seconds.
4. On counter save, captured values for that camera are merged into `custom_fields` when the operator did not provide a non-empty value. Captured values are consumed by the save and are not re-applied to later saves.
5. Stopping the extension clears its pending captured values.

## ⚙️ Reading settings in a worker

```python
def initialize(self, context):
    self.device = context.config.get("device", "cpu")
    self.confidence = float(context.config.get("confidence", 0.5))

    for camera_id, camera in context.camera_settings.items():
        if camera.get("enabled", False):
            threshold = camera.get("min_width", 40)
```

To use the latest saved settings without restarting the worker:

```python
payload = host.get_config()
settings = payload["config"]
camera_settings = payload["camera_settings"]
```

Changing settings can automatically restart a running worker so that it receives a fresh context. Extensions can also subscribe to `settings.changed` through the Host API; the event payload does not include secret values, so read fresh values through `host.get_config()`.


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](settings_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
