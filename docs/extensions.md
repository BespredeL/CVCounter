# CVCounter extensions: development and operations

This guide describes the current Extension API (version 1): discovery, lifecycle, Python workers, camera frames, settings,
events, frontend resources, templates, and REST management.

## Overview and lifecycle

An extension is an optional component. It can provide Python processing, consume frames from existing cameras, emit events,
define global and per-camera settings, add counter-form fields, and ship CSS, JavaScript, translations, and Jinja
templates.

The core owns camera connections and the counting pipeline. An extension must consume frames from CVCounter's broker rather
than opening a second RTSP/HTTP stream. Python modules are trusted executable code, not sandboxed plugins. Process mode
helps isolate failures and blocking workloads but does not restrict OS permissions.

Lifecycle:

1. **Discovery** reads and validates manifests; it does not import the Python entry point.
2. **Enable** persists `extensions.<id>.enabled = true` and starts the worker. Saving this switch in Settings does the
   same thing. Neither path restarts the application.
3. **Start** launches an enabled extension that is currently stopped. CVCounter also starts every enabled extension
   when the application process starts (the Werkzeug reloader parent is skipped) and again when a counter starts.
4. **Runtime** consumes frames and/or emits events.
5. **Stop** requests cooperative shutdown and leaves the extension enabled.
6. **Disable** stops the worker and persists the disabled state. If the worker does not stop within the timeout (5
   seconds by default), the request returns `409` and the enabled flag is left unchanged. Settings are retained either way.

Local extensions are discovered from `extensions/<id>/manifest.json`. Installed distributions can also register an entry
point in group `cvcounter.extensions` and ship `cvcounter_extension.json`; local extensions are the recommended
development path. The settings UI renders declared fields. **System Information** (`/system_info`) shows runtime status
and, for an administrator, can start, stop, and restart a worker after confirmation. Those actions use
`POST /settings/api/extensions/<id>/start|stop|restart` and do not restart the application. `GET /settings/api/extensions/status`
only reads status.

## Extension layout

    extensions/example/
      __init__.py
      manifest.json
      extension.py
      backends.py
      requirements.txt
      langs/en.json
      langs/ru.json
      templates/components/status_panel.html
      assets/css/example.css
      assets/js/example.js

Only manifest.json and the Python entry point are essential. The folder name must match the manifest ID. Keep optional
dependencies in the extension's own requirements.txt, not in core requirements.

## Manifest

A minimal manifest:

    {
      "id": "example",
      "name": "Example extension",
      "version": "1.0.0",
      "api_version": 1,
      "entrypoint": "extensions.example.extension:ExampleExtension",
      "description": "Example extension",
      "author": "Your name",
      "capabilities": ["frame_consumer"],
      "execution": "process",
      "frame_delivery": "latest",
      "settings_schema": {},
      "assets": {
        "css": ["assets/css/example.css"],
        "js": ["assets/js/example.js"]
      },
      "ui": {"components": []}
    }

| Field           | Meaning                                                                                                             |
|-----------------|---------------------------------------------------------------------------------------------------------------------|
| id              | Stable ID, 2–64 lowercase letters, digits, or underscores; starts with a letter.                                    |
| name, version   | Required display name and version string.                                                                           |
| api_version     | Currently 1.                                                                                                        |
| entrypoint      | Callable Python target: package.module:Factory.                                                                     |
| capabilities    | Declared integrations. Frame subscription is enabled by frame_consumer, video_processor, detection, or recognition. |
| execution       | thread, process, or auto (default auto; currently resolves to process).                                             |
| frame_delivery  | latest (default) or all.                                                                                            |
| settings_schema | Declarative settings and counter fields.                                                                            |
| assets          | Explicit CSS/JS allow-list.                                                                                         |
| ui              | Extension-owned HTML components.                                                                                       |
| routes          | Optional Flask Blueprint or factory (`package.module:bp`) mounted under `/extensions/<id>`.                            |

Treat id as immutable after release: it is used in configuration, events, translations, and template namespaces.
Unsupported capability strings are descriptive unless the core implements an integration for them.

## Python worker contract

The entry point must be callable without arguments. Its returned object must implement run(stop_event, emit).
initialize(context), stop(), and shutdown() are optional.

    # extensions/example/extension.py
    class ExampleExtension:
        def initialize(self, context):
            self.context = context

        def run(self, stop_event, emit):
            emit({"type": "ready", "message": "Example extension is ready"})
            while not stop_event.wait(0.25):
                # Do a small unit of work; check stop_event regularly.
                pass

        def stop(self):
            pass

        def shutdown(self):
            pass

emit accepts JSON-serializable dictionaries. Use type to identify an event. Do not send NumPy arrays, model instances,
file handles, or other non-serializable values.

ExtensionContext exposes:

- extension_id: manifest ID;
- config: resolved global settings from extensions.<id>.settings, with schema defaults;
- camera_settings: per-camera settings after merging defaults and overrides;
- frames: frame queue for frame-consuming extensions, otherwise None.

Do not expect Flask objects, database sessions, app context, or camera capture handles in a worker.

## Execution and shutdown

| Mode    | Use                                                                                                     |
|---------|---------------------------------------------------------------------------------------------------------|
| thread  | Managed daemon thread for lightweight cooperative work.                                                 |
| process | Separate process using multiprocessing spawn; recommended for CPU/GPU inference and blocking libraries. |
| auto    | Currently resolves to process.                                                                          |

The runner imports the entry point, creates the object, calls initialize(context) if present, emits a running lifecycle
event, then calls run(stop_event, emit). On exit it calls optional stop() and shutdown().

Shutdown is cooperative first. A process that exceeds the requested timeout is terminated. Threads cannot safely be
force-killed: thread extensions must check the stop event and avoid unbounded blocking calls.

## Camera frames

Declare one of the frame capabilities. The worker reads FramePacket objects from context.frames:

    import queue

    def run(self, stop_event, emit):
        while not stop_event.is_set():
            try:
                packet = self.context.frames.get(timeout=0.25)
            except queue.Empty:
                continue
            frame = packet.frame  # BGR NumPy snapshot; read-only.
            emit({
                "type": "frame_processed",
                "camera_id": packet.camera_id,
                "sequence": packet.sequence,
                "timestamp": packet.timestamp
            })

FramePacket fields: camera_id, per-camera sequence, source timestamp, read-only contiguous BGR frame, frame_type (
currently source), and small metadata.

Policies:

- latest: one-slot mailbox; stale waiting frames are discarded. Best for live inference.
- all: bounded queue; new frames are dropped when full.

Frame broker options live in extensions.<id>.frames:

| Key        | Default | Validation                                 |
|------------|--------:|--------------------------------------------|
| queue_size |       2 | Integer 1–64; latest always uses one slot. |
| max_fps    |     5.0 | Number 0–120; 0 means no broker limit.     |
| cameras    |   unset | Optional list of camera IDs.               |

If `frames.max_fps` is omitted, the broker falls back to extension setting `process_fps`, or `5.0` if neither is set. Set `frames.max_fps` to `0` to disable the broker FPS limit. The broker never waits for a consumer; copying and IPC serialization still use CPU and memory.

## Settings schema

Declare settings_schema.tabs, settings_schema.fields, and optionally settings_schema.counter_fields. Supported field
types: text, textarea, number, integer, range, checkbox, select, and zone. A `zone` value is one normalized polygon
with coordinates from 0 to 1. An empty value means the whole frame. A camera-scoped zone opens the shared zone
editor from the camera settings; the extension does not ship its own canvas, snapshot route, or geometry helpers.
Read the stored polygon with `system.utils.recognition_zone`. Saving the zone restarts a running extension so the
worker picks up the new polygon. Set `editor_endpoint` only when that shared editor has to be replaced. Invalid
geometry is rejected.

Scopes and storage:

- extension: extensions.<id>.settings.<key>; shown in a global tab.
- camera: detections.<camera_id>.extensions.<id>.<key>; shown in that camera's settings.
- camera_default: detection_default.extensions.<id>.<key>; shown in default camera settings and inherited unless
  overridden.

For extension scope, tab must be a built-in tab or a tab declared by the same extension. For the other scopes, tab must equal
camera or camera_default.

Example:

    {
      "settings_schema": {
        "tabs": [{"id": "example_options", "title": "Example options"}],
        "fields": [
          {
            "key": "confidence", "label": "Minimum confidence",
            "type": "number", "scope": "extension", "tab": "example_options",
            "default": 0.65, "min": 0, "max": 1, "step": 0.01
          },
          {
            "key": "min_width", "label": "Minimum width",
            "type": "integer", "scope": "camera", "tab": "camera",
            "default": 80, "min": 1
          },
          {
            "key": "enabled", "label": "Enable on this camera",
            "type": "checkbox", "scope": "camera_default",
            "tab": "camera_default", "default": false
          },
          {
            "key": "device", "label": "Device",
            "type": "select", "scope": "extension", "tab": "example_options",
            "default": "cpu", "options": ["cpu", "cuda", "auto"]
          }
        ]
      }
    }

Field properties: key, label, type, scope, tab, default, optional boolean required, optional help and group, non-empty
string options for select, and numeric min, max, step for numeric types. The server validates types, select options, and
numeric bounds. Invalid settings schemas prevent that extension from starting. Unknown configuration keys and
disabled-extension settings are preserved.

At runtime context.config contains extension settings with defaults; context.camera_settings[camera_id] contains camera
defaults merged with camera overrides.

## Counter form fields

An extension can declare fields that are filled by a matching event:

    {
      "settings_schema": {
        "counter_fields": [{
          "key": "vehicle_plate",
          "label": "Vehicle plate",
          "type": "text",
          "event": "plate_recognized",
          "source": "plate",
          "template": "components/vehicle_plate_field.html"
        }]
      }
    }

When the worker emits an event with type plate_recognized, camera_id gate_1, and a plate property, the core exposes
extension.plate_recognized to that camera's counter. source selects the payload property. The core filters by camera ID and
declared event. This is an autofill aid; the operator can edit the value before saving.

An optional `template` property (a relative `.html` path under the extension's `templates/` directory) renders a custom
control instead of the default text input. The template is loaded from the isolated `extension_ui/<id>/` namespace with the
normal page context, including `field`. Unsafe or missing templates fall back to the default input.

After a successful Save, Reset, or New batch request, the counter page dispatches `counter:saved`, `counter:reset`, or
`counter:new-batch` DOM events on `document` so extension scripts can reset their field state.

## Events

Worker emit events must be JSON-compatible dictionaries. The type becomes the suffix of the core event name:
plate_recognized becomes extension.plate_recognized.

The in-process event bus has a bounded history (default 1,000 events), a 65,536-byte UTF-8 payload limit, and
process-lifetime increasing IDs. History is memory-only and lost on restart; it is not durable delivery. Slow
subscribers can lose events. Core code can publish with extension_manager.publish_event(name, payload, source_extension=...);
names are non-empty strings up to 128 characters and payloads are JSON objects.

## Frontend assets and translations

Declare only files that should be public:

    {
      "assets": {
        "css": ["assets/css/example.css"],
        "js": ["assets/js/example.js"]
      }
    }

Only manifest-listed .css and .js files under assets/ are served. Assets are included while the extension is enabled. Never
place secrets, private config, Python source, or model weights there. Namespace CSS and JS identifiers; initialize
scripts only when the extension's own elements exist.

Provide langs/en.json and/or langs/ru.json beside the manifest. Extension translation keys are namespaced as
extension.<id>.<source string> and merged into translations for the configured language.

## HTML components

Declare Jinja components under ui.components:

    {
      "ui": {
        "components": [{
          "id": "status_panel",
          "template": "components/status_panel.html",
          "placement": "after_content"
        }]
      }
    }

Store the file at templates/components/status_panel.html. Supported placements:

- head — document head, after extension CSS;
- body_start — after opening body tag;
- before_content — before the main content block;
- after_content — after the main content block;
- body_end — at the end of body, after core and extension scripts.

Template names use extension_ui/<id>/<relative-path>, e.g. extension_ui/example/components/status_panel.html. IDs must be
unique within the extension. Paths must be relative .html paths without .., empty segments, or backslashes. A component
renders only when the extension is enabled and the file exists inside its templates/ directory.

Templates use the normal Jinja request context and autoescaping. Avoid safe for user or event data. Templates are
trusted server-side code, not a sandbox. Loader paths are registered at app startup: changing the manifest or templates
requires an application restart. Enable/disable changes visibility without rebuilding the loader. current slots are global base-template slots, not page-specific camera/report/counter slots.

## Extension routes

An extension can expose its own Flask routes by declaring `"routes": "extensions.<id>.routes:bp"` (or a factory function returning a `flask.Blueprint`) in `manifest.json`:

    # extensions/example/routes.py
    from flask import Blueprint, jsonify
    from system.auth import login_required

    bp = Blueprint("example", __name__)

    @bp.route("/status", methods=["GET"])
    @login_required
    def status():
        return jsonify({"ok": True})

All extension blueprints are mounted at startup under `/extensions/<id>` (for example `/extensions/example/status`) with an isolated blueprint name `extension_<id>`. Requests to disabled extensions automatically return `404`. Route handlers must explicitly apply authentication (`@login_required` or `@api_key_required`) and avoid `/extensions/<id>/assets/...`, which is reserved for declared static assets. Changes to `routes` require an application restart.

## Installation and operation

1. Put the extension in extensions/<id>/; match folder name and manifest ID.
2. Declare Python dependencies in the manifest: `"dependencies": {"python": "requirements.txt", "optional": true}`.
   `optional: false` makes the installer install that file on every run. An enabled extension
   (`extensions.<id>.enabled: true`) is installed even when the file is optional, because the worker starts with the
   application. Other optional sets are offered by the installer, or installed with `--with-extensions`.
   `pip install -r extensions/<id>/requirements.txt` remains the manual command.
3. Restart CVCounter to refresh discovery and template loaders.
4. Check `GET /api/v1/extensions`. Enable the extension. It starts on the next application start and when a counter
   starts. Use `POST /api/v1/extensions/{id}/start` when you need to launch it without either of those.

The bundled license-plate extension (`extensions/license_plate/`) is the built-in reference implementation. The installer
installs its requirements when the extension is enabled. They can also be installed with
`pip install -r extensions/license_plate/requirements.txt`.
The CPU backend uses `fast-alpr[onnx]`; GPU use requires compatible ONNX Runtime GPU and `fast-alpr[onnx-gpu]`.

Enable persists permission. An enabled extension is started by application startup and by counter startup; Start
launches it immediately. Stop leaves it enabled. Disable stops it and persists the disabled state, unless stop times
out. Settings are retained. Changes to Python code, dependencies, manifest, or templates require an application restart.
Changes to a running worker's settings generally require stop/start to rebuild its context.

## REST API

All endpoints are under /api/v1 and require an API key. Read role is required for GET; admin role for POST lifecycle
actions.

| Method | Endpoint              | Role  | Purpose                                       |
|--------|-----------------------|-------|-----------------------------------------------|
| GET    | /extensions              | read  | List discovered extensions and states.           |
| GET    | /extensions/{id}         | read  | Metadata, settings-schema error, frame stats. |
| GET    | /extensions/events       | read  | Recent events by ID cursor.                   |
| GET    | /extensions/frames/stats | read  | Frame delivery/drop statistics.               |
| POST   | /extensions/{id}/enable  | admin | Persist enablement.                           |
| POST   | /extensions/{id}/disable | admin | Stop and persist disablement.                 |
| POST   | /extensions/{id}/start   | admin | Start enabled extension.                         |
| POST   | /extensions/{id}/stop    | admin | Stop extension.                                  |
| POST   | /extensions/{id}/restart | admin | Restart enabled extension.                       |

Examples:

    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/example/enable
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/example/start
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/example/stop
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/example/disable
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" "http://127.0.0.1:8080/api/v1/extensions/events?after_id=0&limit=100"
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/frames/stats

Events accepts `after_id` (non-negative integer) and `limit` (1–500, default 100). Stop/restart accept optional JSON `{"timeout": 5}`; timeout is 0–60 seconds.

## Testing and troubleshooting

Before release, test manifest validation, entry-point imports, optional dependencies, all assets/templates, settings defaults and overrides, cooperative stop, missing/malformed frames, inference failures, slow consumers, event serialization, and disable behavior.

| Symptom             | Check                                                                                               |
|---------------------|-----------------------------------------------------------------------------------------------------|
| Not listed          | Manifest JSON, folder/ID match, API version, discovery logs, duplicate IDs.                         |
| Cannot enable       | Settings schema and config value types.                                                             |
| Enabled but stopped | Confirm startup ran in the worker process, then start explicitly or start a counter; inspect status and worker events. |
| Worker exits        | Entry point, imports, dependencies, traceback.                                                      |
| No frames           | Frame capability, running state, active camera stream, camera allow-list and camera enable setting. |
| UI missing          | Extension enabled, manifest declaration, placement, exact path, app restart.                           |
| Asset missing       | Manifest allow-list, file path, enabled state, browser cache.                                       |

## Security and performance

Install only trusted extensions; Python code runs with application OS permissions. Process mode is not a sandbox. Declared
assets are public. Validate external input and event payloads. Keep events small and JSON-compatible; event history is
bounded and non-durable. Treat frames as read-only, do not retain them indefinitely, and do not open duplicate camera
streams. Keep thread workers cooperative. Bound queues and inference rates so a slow extension drops work rather than
stalling counting. Namespace CSS, JS, translations, component IDs, and template paths.
