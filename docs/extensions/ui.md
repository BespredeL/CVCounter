# Extension UI: assets, templates, slots, JavaScript SDK, and HTTP routes

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](ui_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](ui.md) · [🇷🇺 Русская версия](ui_ru.md)

UI integrations are declared in the manifest. Their code runs in the CVCounter web application context, not inside the Python worker. Declare `assets`, `ui`, and `routes` under `contributes`.

## 🖥️ CSS and JavaScript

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

Files must exist in the extension directory. Only public CSS/JS files should be listed. Assets are included while the extension is enabled.

Layout:

```text
extensions/example/
└── assets/
    ├── css/example.css
    └── js/example.js
```

Extension JS files are loaded with `defer`, after the built-in `extension-sdk.js` helper. Recommendations:

- Prefix CSS classes and JS events with the extension ID.
- Do not put secrets, private configuration, or model weights in public assets.
- Do not rely on load order between different extensions unless it is explicitly guaranteed.

## 🧩 JavaScript SDK

`static/assets/js/extension-sdk.js` is loaded on every page before extension assets and exposes `window.CVCounterExtensions` (also available as `window.CVCounter.extensions`).

```javascript
const sdk = window.CVCounterExtensions;
const ext = sdk.forExtension("example");

// React to an extension event from a worker or another extension.
ext.on("extension.example.status", (event) => {
    console.log(event.name, event.payload);
});

// Optional camera filter.
ext.on("extension.example.plate_recognized", (event) => { /* ... */ }, {
    cameraId: sdk.location,
});

// Core counter page events.
ext.onCore("counter:saved", () => { /* ... */ });

// Read/update extension counter fields.
const plate = ext.field("vehicle_plate");
if (plate) ext.setFieldValue(plate, "A123BC");

// Call the extension's Flask route (mounted under /extensions/example).
const status = await ext.fetchJson("/status");
```

SDK surface:

| Member | Purpose |
|---|---|
| `sdk.version` | SDK version (`1.0.0`). |
| `sdk.location` | Current counter location from `COUNTER_PAGE_OPTIONS`, or `null`. |
| `sdk.options` | Page bootstrap options. |
| `sdk.socket()` | Shared Socket.IO connection (`window.socket`). |
| `sdk.on(name, handler, {cameraId, once})` | Subscribe to `extension_event` Socket.IO messages matching exact name or `*` pattern. Returns an unsubscribe function. |
| `sdk.once(name, handler, options)` | One-shot subscription. |
| `sdk.off(name, handler)` | Remove a handler registered with `on`. |
| `sdk.onCore(name, handler, {once})` | Listen to core DOM events (`counter:saved`, `counter:reset`, `counter:new-batch`). Returns an unsubscribe function. |
| `sdk.emitCore(name, detail)` | Dispatch a core-style DOM `CustomEvent` on `document`. |
| `sdk.fields(extensionId)` | All counter form controls with `data-extension-field="<id>.*"`. |
| `sdk.field(extensionId, key)` | One counter form control. |
| `sdk.setFieldValue(target, value, {dispatch})` | Set a field value and dispatch `input`/`change` events. |
| `sdk.toast(message, type)` | Show a Bootstrap toast via `window.showToast` when available. |
| `sdk.ready(callback)` | Run once the DOM is ready. |
| `sdk.fetchJson(url, options)` | Fetch wrapper that serializes JSON bodies, parses JSON responses, and throws on HTTP errors. |
| `sdk.forExtension(extensionId)` | Extension-scoped helper with `fields()`, `field(key)`, `url(path)`, `fetchJson(path, options)`, `on`, `once`, `off`, `onCore`, `toast`, `ready`, and `setFieldValue`. |

The Socket.IO event name is `extension_event`; payloads are EventBus event objects (`id`, `name`, `payload`, `source_extension`, `timestamp`). Extension scripts can also listen to Socket.IO directly without the SDK.

## 📌 Jinja components and named slots

Declaration:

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

File: `extensions/example/templates/components/status_panel.html`.

### Global placements

| Placement | Location |
|---|---|
| `head` | Inside head, after extension CSS |
| `body_start` | Immediately after opening body |
| `before_content` | Before main content |
| `after_content` | After main content |
| `body_end` | At the end of body |

### Named slots

| Slot | Location |
|---|---|
| `page.header.actions` | Page header actions area |
| `dashboard.before_cards` | Dashboard, before the counters section |
| `dashboard.after_cards` | Dashboard, after the counters section |
| `counter.sidebar.top` | Counter page, top of the right sidebar |
| `counter.sidebar.bottom` | Counter page, bottom of the right sidebar |
| `counter.settings.top` | Counter settings form, before built-in fields |
| `counter.settings.bottom` | Counter settings form, after extension settings |
| `settings.before_tabs` | Settings page, before the tabs layout |
| `settings.after_tabs` | Settings page, after the tabs layout |

Templates render a slot with the shared macro:

```jinja
{% from 'partials/extension_slot.html' import render_slot with context %}
{{ render_slot('counter.sidebar.top') }}
```

Each component is wrapped in `<div class="extension-slot" data-extension-slot="..." data-extension-id="..." data-extension-component="...">`. Inside the component template, the current slot context is available through `slot_extension_id` and `slot_component_id`; the normal Jinja request context (for example `location`, `extension_settings`, translations) is also available.

Components use the normal Jinja request context and autoescaping. They are trusted server-side templates, not a sandbox. Do not use `safe` with user data.

The path must be a relative HTML path under templates, without absolute paths, `..`, `.`, empty segments, or backslashes. Template directories are registered at application startup; changes require a restart.

## 📌 Custom counter-field template

`counter_fields[].template` points to an HTML file under `templates/`, for example:

`components/plate_field.html`

The template is loaded under this namespace:

`extension_ui/<extension_id>/components/plate_field.html`

Counter-field templates receive prepared values including `extension_id`, `key`, `name`, `label`, `type`, `event`, `source`, `camera_id`, and `template`; `extension_event` and `extension_source` are also used by the JavaScript integration. Compare with the [reference template](../../extensions/license_plate/templates/components/vehicle_plate_field.html).

If the path is unsafe or the file is missing, the standard text input is used. The template receives a `field` object. Fields with `persist: "event"` are not rendered in the operator form at all; they are merged on the server when the counter is saved.

## 🖥️ HTTP routes

```json
{
  "contributes": {
    "routes": "extensions.example.routes:bp"
  }
}
```

In the module:

```python
from flask import Blueprint, jsonify
from system.auth import login_required

bp = Blueprint("example", __name__)

@bp.get("/status")
@login_required
def status():
    return jsonify({"ok": True})
```

The Blueprint is mounted under `/extensions/<id>`; the resulting URL is `/extensions/example/status`.

A Blueprint factory is also accepted. If it has a positional parameter, the manager passes the ExtensionManager.

Requests to disabled extension routes return 404. Authorization must still be declared explicitly on every protected handler. The enabled check is not authentication.

The path `/extensions/<id>/assets/...` is reserved for extension static files.

## 📌 Translations

Place files in `langs/ru.json` and `langs/en.json`. Translation namespace:

`extension.<id>.<source string>`

Keep source strings stable and use matching keys across language files.

## 🖥️ Frontend guidance

- Do not assume a DOM element exists on every page; check before initialization.
- Avoid duplicate event-handler registration if code may initialize more than once.
- Check the event `camera_id` before populating fields for a specific camera.
- Treat event payloads as untrusted and insert text with `textContent`, not unsafe HTML.
- Prefer the SDK (`on`, `onCore`, `forExtension`) over creating additional Socket.IO connections.
- Do not rely on slot order between different extensions.


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](ui_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
