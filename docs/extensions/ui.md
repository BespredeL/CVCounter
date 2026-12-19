# Extension UI: assets, templates, and HTTP routes

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](ui_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](ui.md) · [🇷🇺 Русская версия](ui_ru.md)

UI integrations are declared in the manifest. Their code runs in the CVCounter web application context, not inside the Python worker.

## 🖥️ CSS and JavaScript

```json
{
  "assets": {
    "css": ["assets/css/example.css"],
    "js": ["assets/js/example.js"]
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

Recommendations:
- Prefix CSS classes and JS events with the extension ID.
- Do not put secrets, private configuration, or model weights in public assets.
- Do not rely on load order between different extensions unless it is explicitly guaranteed.

## 📌 Jinja components

Declaration:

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

File: `extensions/example/templates/components/status_panel.html`.

Supported placements:

| Placement | Location |
|---|---|
| `head` | Inside head, after extension CSS |
| `body_start` | Immediately after opening body |
| `before_content` | Before main content |
| `after_content` | After main content |
| `body_end` | At the end of body |

Components use the normal Jinja request context and autoescaping. They are trusted server-side templates, not a sandbox. Do not use `safe` with user data.

The path must be a relative HTML path under templates, without absolute paths, `..`, `.`, empty segments, or backslashes. Template directories are registered at application startup; changes require a restart.

## 📌 Custom counter-field template

`settings_schema.counter_fields[].template` points to an HTML file under `templates/`, for example:

`components/plate_field.html`

The template is loaded under this namespace:

`extension_ui/<extension_id>/components/plate_field.html` Counter-field templates receive prepared values including `extension_id`, `key`, `name`, `label`, `type`, `event`, `source`, `camera_id`, and `template`; `extension_event` and `extension_source` are also used by the JavaScript integration. Compare with the [reference template](../../extensions/license_plate/templates/components/vehicle_plate_field.html).

If the path is unsafe or the file is missing, the standard text input is used. The template receives a `field` object.

## 🖥️ HTTP routes

In the manifest:

```json
{
  "routes": "extensions.example.routes:bp"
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


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](ui_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
