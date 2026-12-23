# Practical Extension Examples

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](examples_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](examples.md) · [🇷🇺 Русская версия](examples_ru.md)

## 📚 Table of Contents

- [General rules](#general-rules)
- [1. Hello — background worker](#1-hello-background-worker)
- [2. Frame Counter — consume camera frames](#2-frame-counter-consume-camera-frames)
- [3. Configurable — global and camera settings](#3-configurable-global-and-camera-settings)
- [4. Full UI - worker, counter field, HTTP, and frontend](#4-full-ui-worker-counter-field-http-and-frontend)
- [5. Webhook demo - worker, Host API, named slot, and JavaScript SDK](#5-webhook-demo---worker-host-api-named-slot-and-javascript-sdk)
- [Installing and running the examples](#installing-and-running-the-examples)
- [Troubleshooting](#troubleshooting)
- [Further reading](#further-reading)

---



All examples use the single manifest format: declarations live under `contributes`. Example 5 also demonstrates the Host API, named UI slots, and the JavaScript SDK. They complement the [developer guide](../extensions.md) and the [manifest](manifest.md), [settings](settings.md), [Runtime API](runtime.md), and [UI](ui.md) references.

> **Security:** Extensions are trusted Python code. Process execution is not a security sandbox.

## 📌 General rules

- A local extension lives in extensions/<id>/; the directory name must match the manifest ID.
- Entrypoints use the python.module:Factory format.
- A worker implements run(stop_event, emit), checks stop_event regularly, and uses timeouts for blocking operations.
- Consume frames through context.frames; do not open a second camera connection.
- Events should contain small JSON-serializable values.
- Restart CVCounter after changing a manifest.

---

## 1. Hello — background worker

### Layout

~~~text
extensions/hello_extension/
├── __init__.py
├── manifest.json
└── extension.py
~~~

Create an empty __init__.py.

### manifest.json

~~~json
{
  "id": "hello_extension",
  "name": "Hello Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.hello_extension.extension:HelloExtension",
  "execution": "process",
  "contributes": {
    "capabilities": []
  }
}
~~~

### extension.py

~~~python
class HelloExtension:
    def initialize(self, context):
        self.extension_id = context.extension_id

    def run(self, stop_event, emit):
        emit({"type": "ready", "message": "Hello from CVCounter"})

        heartbeat = 0
        while not stop_event.wait(10):
            heartbeat += 1
            emit({"type": "heartbeat", "number": heartbeat})
~~~

### Verify it

1. Restart CVCounter.
2. Enable Hello Extension in extension settings.
3. Check the worker state and events through the extensions API or application log.
4. Disable the extension and confirm that the worker exits.

stop_event.wait(10) provides an interval while allowing the wait to end promptly when shutdown is requested. Avoid unbounded blocking calls.

---

## 2. Frame Counter — consume camera frames

This example subscribes to frames from existing cameras and publishes an event with image dimensions every 30 received frames.

### Layout

~~~text
extensions/frame_counter/
├── __init__.py
├── manifest.json
└── extension.py
~~~

### manifest.json

~~~json
{
  "id": "frame_counter",
  "name": "Frame Counter",
  "version": "1.0.0",
  "entrypoint": "extensions.frame_counter.extension:FrameCounter",
  "execution": "process",
  "frame_delivery": "latest",
  "contributes": {
    "capabilities": ["frame_consumer"]
  }
}
~~~

### extension.py

~~~python
import queue


class FrameCounter:
    def initialize(self, context):
        self.context = context

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            camera_id = packet.camera_id
            processed[camera_id] = processed.get(camera_id, 0) + 1
            height, width = packet.frame.shape[:2]

            if processed[camera_id] % 30 == 0:
                emit({
                    "type": "frame_sampled",
                    "camera_id": camera_id,
                    "sequence": int(packet.sequence),
                    "width": int(width),
                    "height": int(height),
                    "processed": processed[camera_id]
                })
~~~

### How it works

1. The frame_consumer capability enables a FrameBroker subscription.
2. The worker reads the queue from context.frames.
3. FramePacket contains camera_id, sequence, timestamp, frame, and metadata.
4. The queue read uses a timeout so the worker can respond to shutdown.
5. The event contains metadata, not the image itself.

Treat packet.frame as read-only. Make a copy before modifying it. Do not retain frames in an unbounded collection. The latest policy keeps one slot per camera, but it does not guarantee delivery of every frame: new frames can be dropped while the previous frame for that camera is still queued.

---

## 3. Configurable — global and camera settings

The global threshold applies to the whole extension. The enabled flag sets the default for cameras, while sample_every can be overridden for an individual camera.

### manifest.json

~~~json
{
  "id": "configurable_extension",
  "name": "Configurable Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.configurable_extension.extension:ConfigurableExtension",
  "execution": "process",
  "contributes": {
    "capabilities": ["frame_consumer"],
    "settings": {
      "tabs": [
        {
          "id": "configurable_options",
          "title": "Processing options"
        }
      ],
      "fields": [
        {
          "key": "threshold",
          "label": "Brightness threshold",
          "type": "number",
          "scope": "extension",
          "tab": "configurable_options",
          "default": 120,
          "min": 0,
          "max": 255,
          "step": 1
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
          "key": "sample_every",
          "label": "Sample every N frames",
          "type": "integer",
          "scope": "camera",
          "tab": "camera",
          "default": 10,
          "min": 1,
          "max": 300
        }
      ]
    }
  }
}
~~~

### extension.py

~~~python
import queue


class ConfigurableExtension:
    def initialize(self, context):
        self.context = context
        self.threshold = float(context.config.get("threshold", 120))

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            camera_id = packet.camera_id
            settings = self.context.camera_settings.get(camera_id, {})
            if not settings.get("enabled", False):
                continue

            processed[camera_id] = processed.get(camera_id, 0) + 1
            sample_every = max(1, int(settings.get("sample_every", 10)))
            if processed[camera_id] % sample_every:
                continue

            brightness = float(packet.frame.mean())
            emit({
                "type": "brightness_sample",
                "camera_id": camera_id,
                "sequence": int(packet.sequence),
                "brightness": round(brightness, 2),
                "above_threshold": brightness >= self.threshold
            })
~~~

### Where values are available

| Scope | Configured at | Read from |
|---|---|---|
| extension | Extension-wide settings | context.config |
| camera_default | Default for cameras | context.camera_settings[camera_id] |
| camera | Per-camera override | context.camera_settings[camera_id] |

The manager passes merged camera settings: per-camera values take precedence over defaults. Changing settings for a running worker can trigger a restart so it receives the updated context. See the [settings reference](settings.md).

---

## 4. Full UI — worker, counter field, HTTP, and frontend

This combined example consumes frames, publishes a brightness measurement, lets the core expose the value in a counter text field, and adds a protected HTTP endpoint and a UI component.

It demonstrates integration points, not an object-detection algorithm.

### Layout

~~~text
extensions/full_ui_extension/
├── __init__.py
├── manifest.json
├── extension.py
├── routes.py
├── assets/
│   ├── css/full-ui.css
│   └── js/full-ui.js
└── templates/
    └── components/status_panel.html
~~~

Create an empty __init__.py.

### manifest.json

~~~json
{
  "id": "full_ui_extension",
  "name": "Full UI Extension",
  "version": "1.0.0",
  "entrypoint": "extensions.full_ui_extension.extension:FullUIExtension",
  "execution": "process",
  "frame_delivery": "latest",
  "contributes": {
    "capabilities": ["frame_consumer"],
    "settings": {
      "tabs": [
        {
          "id": "full_ui_options",
          "title": "Full UI options"
        }
      ],
      "fields": [
        {
          "key": "sample_every",
          "label": "Sample every N frames",
          "type": "integer",
          "scope": "extension",
          "tab": "full_ui_options",
          "default": 15,
          "min": 1,
          "max": 300
        },
        {
          "key": "enabled",
          "label": "Enable on new cameras",
          "type": "checkbox",
          "scope": "camera_default",
          "tab": "camera_default",
          "default": false
        }
      ]
    },
    "counter_fields": [
      {
        "key": "brightness",
        "label": "Average brightness",
        "event": "brightness_sampled",
        "source": "brightness"
      }
    ],
    "routes": "extensions.full_ui_extension.routes:bp",
    "assets": {
      "css": ["assets/css/full-ui.css"],
      "js": ["assets/js/full-ui.js"]
    },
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
}
~~~

### extension.py

~~~python
import queue


class FullUIExtension:
    def initialize(self, context):
        self.context = context
        self.sample_every = max(1, int(context.config.get("sample_every", 15)))

    def run(self, stop_event, emit):
        frames = self.context.frames
        if frames is None:
            raise RuntimeError("Frame subscription is unavailable")

        processed = {}
        while not stop_event.is_set():
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue

            settings = self.context.camera_settings.get(packet.camera_id, {})
            if not settings.get("enabled", False):
                continue

            processed[packet.camera_id] = processed.get(packet.camera_id, 0) + 1
            if processed[packet.camera_id] % self.sample_every:
                continue

            brightness = round(float(packet.frame.mean()), 2)
            emit({
                "type": "brightness_sampled",
                "camera_id": packet.camera_id,
                "sequence": int(packet.sequence),
                "brightness": brightness,
                "field_values": {"brightness": str(brightness)}
            })
~~~

### routes.py

~~~python
from flask import Blueprint, jsonify
from system.auth import login_required

bp = Blueprint("full_ui_extension", __name__)


@bp.get("/status")
@login_required
def status():
    return jsonify({
        "id": "full_ui_extension",
        "status": "available"
    })
~~~

The resulting URL is /extensions/full_ui_extension/status. Authorization is explicit in the handler. Enabling an extension does not replace access control.

### templates/components/status_panel.html

~~~html
<section class="full-ui-extension-panel" data-full-ui-extension>
  <h2>Full UI Extension</h2>
  <p>Sample extension UI is loaded.</p>
  <button type="button" data-full-ui-refresh>Check endpoint</button>
  <output data-full-ui-status aria-live="polite"></output>
</section>
~~~

### assets/css/full-ui.css

~~~css
.full-ui-extension-panel {
  margin-block: 1rem;
  padding: 1rem;
  border: 1px solid var(--border-color, #ccc);
  border-radius: 0.5rem;
}

.full-ui-extension-panel output {
  display: block;
  margin-top: 0.5rem;
}
~~~

### assets/js/full-ui.js

~~~javascript
(() => {
  const panel = document.querySelector("[data-full-ui-extension]");
  if (!panel || panel.dataset.initialized === "true") return;

  panel.dataset.initialized = "true";
  const button = panel.querySelector("[data-full-ui-refresh]");
  const output = panel.querySelector("[data-full-ui-status]");

  button?.addEventListener("click", async () => {
    output.textContent = "Checking...";
    try {
      const response = await fetch(
        "/extensions/full_ui_extension/status",
        { credentials: "same-origin" }
      );
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      output.textContent = "Status: " + data.status;
    } catch (error) {
      output.textContent = "Request failed: " + error.message;
    }
  });
})();
~~~

### What this demonstrates

1. The worker consumes frames through FrameBroker and publishes a compact event.
2. The event includes camera_id and field_values.brightness. The counter_fields declaration connects it to a counter text field.
3. The camera enabled flag controls processing for that camera.
4. The Blueprint is mounted under /extensions/full_ui_extension.
5. The Jinja component is inserted at after_content; CSS and JS are loaded from assets.
6. JavaScript checks for the DOM element, avoids duplicate initialization, and writes the response through textContent.

The counter field appears only when the extension and its camera-level enabled flag are active. The current counter_fields implementation creates text fields; numeric and other field types are not supported.

---

## 5. Webhook demo — worker, Host API, named slot, and JavaScript SDK

A complete, ready-to-copy example is shipped in [`examples/extensions/webhook_demo/`](../examples/extensions/webhook_demo/). Copy that folder to `extensions/webhook_demo/` to load it.

### Layout

```text
examples/extensions/webhook_demo/
├── __init__.py
├── manifest.json
├── extension.py
├── assets/js/webhook-demo.js
└── templates/components/status.html
```

### What it demonstrates

1. **Unversioned manifest**: all declarations under `contributes` (`capabilities`, `settings`, `events`, `assets`, `ui`).
2. **New field types**: `endpoint` (`text`, required), `token` (`secret`, blank keeps the stored value), `headers` (`json` object), and `events` (`list` of strings).
3. **Event contract**: `contributes.events.publishes` / `subscribes` declares `extension.webhook_demo.*` and `counter.*` / `camera.stopped` / `settings.changed`.
4. **Host API**: `context.host` is used for `host.get_config()`, `host.storage_set()`, `host.subscribe()`, `host.wait_event()`, and `host.log()`.
5. **Named UI slot**: the status widget declares `"placement": "counter.sidebar.bottom"`.
6. **JavaScript SDK**: `assets/js/webhook-demo.js` uses `window.CVCounterExtensions.forExtension("webhook_demo")` with `.on(...)` for worker events and `.onCore("counter:saved", ...)` for counter page events.

### How it works

- The worker subscribes to `counter.*`, `camera.stopped`, and `settings.changed` through the Host API.
- Matching events are POSTed as JSON to the configured endpoint with up to three attempts; optional extra headers and a Bearer token are sent.
- Delivery counters and status are persisted through extension storage and emitted as `extension.webhook_demo.status` so the slot widget can update.
- The worker writes operational logs through `host.log(...)`; they go to the application log and are not published as EventBus events.

### Verify it

1. Enable the extension, set an endpoint URL (for example a local request bin), and save the settings.
2. Open the counter page: the widget appears at the bottom of the right sidebar.
3. Save a count or stop a camera, and confirm the webhook receives the event and the widget updates.

---

## 📦 Installing and running the examples

For each example:

1. Create a directory under extensions/ whose name matches the manifest ID.
2. Add the files shown above and an empty __init__.py.
3. Validate the manifest JSON and file paths.
4. Install any extra dependencies required by your algorithm.
5. Restart CVCounter.
6. Enable the extension in settings and check its status.
7. For frame examples, enable the camera-level enabled setting for the relevant camera.

The core supplies frames as NumPy BGR arrays. If you use OpenCV, PyTorch, or OCR libraries, declare and document those dependencies separately.

## 📌 Troubleshooting

| Problem | Check |
|---|---|
| Extension not discovered | Directory name, ID, JSON syntax, manifest validation errors, and application restart. |
| Import error | Entrypoint, __init__.py, dependencies, and Python environment. |
| Worker immediately fails | Errors in initialize()/run(), context.frames availability, and settings. |
| No frames received | frame_consumer capability, camera activity, and camera-level enabled value. |
| Counter field stays empty | Event name, camera_id, and field_values key. |
| HTTP endpoint returns 404 | Extension is enabled, routes is declared, and the app was restarted. |
| UI does not appear | ui.components declaration, template file, and extension state. |
| JavaScript fails | Browser console, DOM element, endpoint URL, and authentication. |

## 📌 Further reading

- [Manifest](manifest.md)
- [Settings](settings.md)
- [Runtime API](runtime.md)
- [UI and integrations](ui.md)
- [Developer guide](../extensions.md)
- [Reference implementation: License Plate](../../extensions/license_plate/)


---

## 📚 Related documentation

- [Documentation home](README.md)
- [Other language version](examples_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
