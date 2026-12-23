# 🧩 Developing CVCounter Extensions

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Extensions](https://img.shields.io/badge/Extensions-Guide-458a7b.svg)](extensions_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](extensions_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇬🇧 English version](extensions.md) · [🇷🇺 Русская версия](extensions_ru.md)

## 📚 Table of Contents

- [1. How the system works](#1-how-the-system-works)
- [2. Where to put an extension](#2-where-to-put-an-extension)
- [3. Quick start: your first extension](#3-quick-start-your-first-extension)
- [4. Choose the capability you need](#4-choose-the-capability-you-need)
- [5. Practical guidelines](#5-practical-guidelines)
- [6. Installation and dependencies](#6-installation-and-dependencies)
- [7. Management and REST API](#7-management-and-rest-api)
- [8. Troubleshooting and release checklist](#8-troubleshooting-and-release-checklist)
- [9. Reference implementation](#9-reference-implementation)
- [Extension documentation](#extension-documentation)
- [See also](#see-also)
- [Related documentation](#related-documentation)

---




This is the getting-started guide for extension authors. It takes you from the initial idea to a working extension. Detailed API contracts live in dedicated reference documents; this guide intentionally avoids duplicating them.

The extension manifest has a single, unversioned format: all integration points are declared inside `contributes`. There is no `api_version` field and no backward-compatibility layer for older layouts.

> **Security:** An extension is trusted Python code running with the OS permissions of CVCounter. The `process` mode isolates execution in a separate process, but it is not a sandbox and does not restrict filesystem, network, or OS access.

## 📌 1. How the system works

An extension can run background work, consume frames from existing cameras, publish events, declare settings, add counter-form fields, register HTTP routes, and provide its own UI integrations.

CVCounter remains responsible for camera connections, video streams, counting, and application configuration. Do not open a second RTSP/HTTP connection to a camera; use FrameBroker.

| Component | Responsibility |
|---|---|
| ExtensionRegistry | Discovers manifests without importing extension code. |
| ExtensionManifest | Validates and normalizes a manifest. |
| ExtensionManager | Coordinates settings, lifecycle, and integrations. |
| ExtensionSupervisor | Starts and supervises workers. |
| FrameBroker | Delivers frames asynchronously through bounded queues. |
| EventBus | Keeps recent in-memory events and exposes them to consumers. |
| ExtensionSettingsRegistry | Validates settings declarations from manifests and prepares UI fields. |
| Runtime settings schema | Builds host-owned runtime fields (enable toggle, worker scaling, queue size, FPS limit) for every extension. |

## 🧩 2. Where to put an extension

Local extensions live in `extensions/<id>/`. Minimal layout:

```text
extensions/
└── example/
    ├── manifest.json
    └── extension.py
```

The folder name must match the manifest `id`. Add `assets/`, `templates/`, `langs/`, and other files as needed.

Installed Python distributions are also supported through an entry point in the `cvcounter.extensions` group and a `cvcounter_extension.json` file in the distribution root. The entry-point name must match the manifest ID. See [Installation and dependencies](#6-installation-and-dependencies).

## 🧩 3. Quick start: your first extension

Create `extensions/example/manifest.json`:

```json
{
  "id": "example",
  "name": "Example",
  "version": "1.0.0",
  "entrypoint": "extensions.example.extension:ExampleExtension",
  "execution": "process",
  "contributes": {
    "capabilities": [],
    "settings": {
      "tabs": [
        {
          "id": "example_settings",
          "title": "Example settings"
        }
      ],
      "fields": [
        {
          "key": "message",
          "label": "Message",
          "type": "text",
          "scope": "extension",
          "tab": "example_settings",
          "default": "Hello from extension"
        }
      ]
    }
  }
}
```

Create `extensions/example/extension.py`:

```python
class ExampleExtension:
    def initialize(self, context):
        self.message = context.config.get("message", "Hello")

    def run(self, stop_event, emit):
        emit({
            "type": "ready",
            "message": self.message,
        })

        while not stop_event.wait(0.5):
            # Perform a small unit of background work.
            pass
```

What happens:

1. `manifest.json` declares the ID, entry point, execution mode, and one setting.
2. `entrypoint` points to the `ExampleExtension` class.
3. The core creates the object and calls `initialize(context)` with its settings.
4. It then starts `run(stop_event, emit)`.
5. The worker publishes a `ready` event and waits for the stop signal.

Restart CVCounter so the application discovers the new manifest. Then open Settings, enable the extension, and check its state. If the worker does not start, inspect the application log.

This is deliberately minimal. Do not treat it as a template for resource-intensive processing: use the references below when working with frames, events, settings, or UI.

## 📌 4. Choose the capability you need

This guide answers “how do I get started?”. Detailed formats, properties, constraints, and implementation behavior are documented separately.

| If you need to… | Read |
|---|---|
| Configure ID, entry point, capabilities, execution, assets, UI, and routes | [Manifest reference](extensions/manifest.md) |
| Create global and camera settings, tabs, typed fields, and counter fields | [Settings and field schema](extensions/settings.md) |
| Implement workers, read ExtensionContext, consume FramePacket, publish events, and shut down safely | [Runtime API](extensions/runtime.md) |
| Add CSS/JS, Jinja templates, named UI slots, JavaScript SDK, HTTP routes, and translations | [UI and integrations](extensions/ui.md) |

Recommended order: manifest, settings, then runtime. Add UI only when the core's built-in functionality is not enough.

## 🖥️ 5. Practical guidelines

- **Do not open your own camera connection.** Consume frames delivered by FrameBroker.
- **Do not block a worker forever.** Use timeouts and check `stop_event` regularly.
- **Do not send images through EventBus.** Publish small JSON events; process frames through the frame queue.
- **Treat frames as immutable.** Copy an image before modifying it.
- **Do not rely on guaranteed event delivery.** EventBus and worker queues are bounded and intended for live communication, not critical data storage.
- **Do not treat process mode as a sandbox.** The extension retains the permissions of the CVCounter user/container.
- **Do not change the ID after release.** It is used in configuration, events, URLs, and namespaces.
- **Recheck settings after schema changes.** Persisted values and new defaults may coexist.

For exact behavior and current limitations, use the relevant API reference.

## 📦 6. Installation and dependencies

For a local extension:

1. Put it in `extensions/<id>/`.
2. Make sure the folder name matches the manifest ID.
3. Install dependencies into the same Python environment used by CVCounter.
4. Restart the application to rediscover the manifest.
5. Enable the extension in Settings.

For example, install dependencies for the bundled license-plate extension with:

```bash
pip install -r extensions/license_plate/requirements.txt
```

Do not install dependencies into system Python if CVCounter runs in a virtual environment or container.

To distribute an extension as a Python package, use the `cvcounter.extensions` entry-point group and the `cvcounter_extension.json` manifest. Make sure all runtime dependencies are declared and installed with the package.

## 🔌 7. Management and REST API

The extension management API is under `/api/v1` and requires an API key. GET requests require the `read` or `admin` role; lifecycle POST operations require `admin`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/extensions` | List discovered extensions and their states. |
| GET | `/extensions/{id}` | Extension metadata, schema errors, and statistics. |
| GET | `/extensions/events` | Events after the specified ID. |
| GET | `/extensions/frames/stats` | Frame delivery statistics. |
| POST | `/extensions/{id}/enable` | Enable the extension and start its worker. |
| POST | `/extensions/{id}/disable` | Stop the worker and disable the extension. |
| POST | `/extensions/{id}/start` | Start an enabled extension. |
| POST | `/extensions/{id}/stop` | Stop the worker without changing the enabled flag. |
| POST | `/extensions/{id}/restart` | Restart an enabled extension. |

Example:

```bash
curl -H "X-API-Key: READ_OR_ADMIN_KEY" \
  http://127.0.0.1:8080/api/v1/extensions

curl -X POST -H "X-API-Key: ADMIN_KEY" \
  http://127.0.0.1:8080/api/v1/extensions/example/enable
```

For request parameters and response details, see the [REST API reference](api.md).

## 📌 8. Troubleshooting and release checklist

| Symptom | What to check |
|---|---|
| Extension is not listed | Manifest JSON, folder/ID match, schema errors, duplicate ID, and discovery logs. |
| Worker does not start | Entry point, imports, dependencies, settings, and schema errors. |
| State is `failed` | Traceback, model/device availability, exceptions in `initialize` or `run`. |
| Worker receives no frames | Frame capability, active camera, camera filter, and camera-level `enabled` setting. |
| Setting is missing | `scope`, `tab`, unique `scope + key`, and supported field type. |
| Counter field is missing | Extension enabled for the camera, matching `event` and `source`. |
| UI does not render | File paths, assets/routes/templates registration, and application restart. |
| Worker does not stop | Blocking operations, timeouts, and `stop_event` handling. |

Before release, test discovery, enable/stop/restart; defaults and camera overrides; empty frames and slow consumers; event serialization; and route/UI file availability.

## 📌 9. Reference implementation

The bundled license-plate extension lives in `extensions/license_plate/`. It is the most complete example of several integrations working together: worker, settings, recognition zones, frame processing, events, counter-form fields, JS/CSS, translations, Jinja templates, and an HTTP endpoint.

Source: [extensions/license_plate](../extensions/license_plate/).

---

## 🧩 Extension documentation

- [Documentation index](extensions/README.md)
- [Practical examples](extensions/examples.md)
- [Manifest](extensions/manifest.md)
- [Settings and field schema](extensions/settings.md)
- [Runtime API](extensions/runtime.md)
- [UI and integrations](extensions/ui.md)

## 📌 See also

- [REST API](api.md)
- [User guide](wiki.md)
- [ML Platform documentation](ml-platform/README.md)
- [Multi-Architecture Platform Overview](multi_architecture_guide.md)


---

## 📚 Related documentation

- [Documentation home](README.md)
- [Other language version](extensions_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
