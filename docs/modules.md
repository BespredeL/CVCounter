# CVCounter modules: development and operations

This guide describes the current Module API (version 1): discovery, lifecycle, Python workers, camera frames, settings,
events, frontend resources, templates, and REST management.

## Overview and lifecycle

A module is an optional extension. It can provide Python processing, consume frames from existing cameras, emit events,
define global and per-camera settings, add counter-form fields, and ship CSS, JavaScript, translations, and Jinja
templates.

The core owns camera connections and the counting pipeline. A module must consume frames from CVCounter's broker rather
than opening a second RTSP/HTTP stream. Python modules are trusted executable code, not sandboxed plugins. Process mode
helps isolate failures and blocking workloads but does not restrict OS permissions.

Lifecycle:

1. **Discovery** reads and validates manifests; it does not import the Python entry point.
2. **Enable** persists modules.<id>.enabled = true; it does not start the worker.
3. **Start** explicitly launches an enabled module.
4. **Runtime** consumes frames and/or emits events.
5. **Stop** requests cooperative shutdown.
6. **Disable** stops the worker and persists the disabled state. Settings are retained.

Modules are not automatically started at application startup. Local modules are discovered from modules/<id>
/manifest.json. Installed distributions can also register an entry point in group cvcounter.modules and ship
cvcounter_module.json; local modules are the recommended development path.

## Module layout

    modules/example/
      __init__.py
      manifest.json
      module.py
      backends.py
      requirements.txt
      langs/en.json
      langs/ru.json
      templates/components/status_panel.html
      assets/css/example.css
      assets/js/example.js

Only manifest.json and the Python entry point are essential. The folder name must match the manifest ID. Keep optional
dependencies in the module's own requirements.txt, not in core requirements.

## Manifest

A minimal manifest:

    {
      "id": "example",
      "name": "Example module",
      "version": "1.0.0",
      "api_version": 1,
      "entrypoint": "modules.example.module:ExampleModule",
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
| ui              | Module-owned HTML components.                                                                                       |
| routes          | Optional Flask Blueprint or factory (`package.module:bp`) mounted under `/modules/<id>`.                            |

Treat id as immutable after release: it is used in configuration, events, translations, and template namespaces.
Unsupported capability strings are descriptive unless the core implements an integration for them.

## Python worker contract

The entry point must be callable without arguments. Its returned object must implement run(stop_event, emit).
initialize(context), stop(), and shutdown() are optional.

    # modules/example/module.py
    class ExampleModule:
        def initialize(self, context):
            self.context = context

        def run(self, stop_event, emit):
            emit({"type": "ready", "message": "Example module is ready"})
            while not stop_event.wait(0.25):
                # Do a small unit of work; check stop_event regularly.
                pass

        def stop(self):
            pass

        def shutdown(self):
            pass

emit accepts JSON-serializable dictionaries. Use type to identify an event. Do not send NumPy arrays, model instances,
file handles, or other non-serializable values.

ModuleContext exposes:

- module_id: manifest ID;
- config: resolved global settings from modules.<id>.settings, with schema defaults;
- camera_settings: per-camera settings after merging defaults and overrides;
- frames: frame queue for frame-consuming modules, otherwise None.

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
force-killed: thread modules must check the stop event and avoid unbounded blocking calls.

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

Frame broker options live in modules.<id>.frames:

| Key        | Default | Validation                                 |
|------------|--------:|--------------------------------------------|
| queue_size |       2 | Integer 1–64; latest always uses one slot. |
| max_fps    |     5.0 | Number 0–120; 0 means no broker limit.     |
| cameras    |   unset | Optional list of camera IDs.               |

If `frames.max_fps` is omitted, the broker falls back to module setting `process_fps`, or `5.0` if neither is set. Set `frames.max_fps` to `0` to disable the broker FPS limit. The broker never waits for a consumer; copying and IPC serialization still use CPU and memory.

## Settings schema

Declare settings_schema.tabs, settings_schema.fields, and optionally settings_schema.counter_fields. Supported field
types: text, textarea, number, integer, range, checkbox, select.

Scopes and storage:

- module: modules.<id>.settings.<key>; shown in a global tab.
- camera: detections.<camera_id>.modules.<id>.<key>; shown in that camera's settings.
- camera_default: detection_default.modules.<id>.<key>; shown in default camera settings and inherited unless
  overridden.

For module scope, tab must be a built-in tab or a tab declared by the same module. For the other scopes, tab must equal
camera or camera_default.

Example:

    {
      "settings_schema": {
        "tabs": [{"id": "example_options", "title": "Example options"}],
        "fields": [
          {
            "key": "confidence", "label": "Minimum confidence",
            "type": "number", "scope": "module", "tab": "example_options",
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
            "type": "select", "scope": "module", "tab": "example_options",
            "default": "cpu", "options": ["cpu", "cuda", "auto"]
          }
        ]
      }
    }

Field properties: key, label, type, scope, tab, default, optional boolean required, optional help and group, non-empty
string options for select, and numeric min, max, step for numeric types. The server validates types, select options, and
numeric bounds. Invalid settings schemas prevent that module from starting. Unknown configuration keys and
disabled-module settings are preserved.

At runtime context.config contains module settings with defaults; context.camera_settings[camera_id] contains camera
defaults merged with camera overrides.

## Counter form fields

A module can declare fields that are filled by a matching event:

    {
      "settings_schema": {
        "counter_fields": [{
          "key": "vehicle_plate",
          "label": "Vehicle plate",
          "type": "text",
          "event": "plate_recognized",
          "source": "plate"
        }]
      }
    }

When the worker emits an event with type plate_recognized, camera_id gate_1, and a plate property, the core exposes
module.plate_recognized to that camera's counter. source selects the payload property. The core filters by camera ID and
declared event. This is an autofill aid; the operator can edit the value before saving.

## Events

Worker emit events must be JSON-compatible dictionaries. The type becomes the suffix of the core event name:
plate_recognized becomes module.plate_recognized.

The in-process event bus has a bounded history (default 1,000 events), a 65,536-byte UTF-8 payload limit, and
process-lifetime increasing IDs. History is memory-only and lost on restart; it is not durable delivery. Slow
subscribers can lose events. Core code can publish with module_manager.publish_event(name, payload, source_module=...);
names are non-empty strings up to 128 characters and payloads are JSON objects.

## Frontend assets and translations

Declare only files that should be public:

    {
      "assets": {
        "css": ["assets/css/example.css"],
        "js": ["assets/js/example.js"]
      }
    }

Only manifest-listed .css and .js files under assets/ are served. Assets are included while the module is enabled. Never
place secrets, private config, Python source, or model weights there. Namespace CSS and JS identifiers; initialize
scripts only when the module's own elements exist.

Provide langs/en.json and/or langs/ru.json beside the manifest. Module translation keys are namespaced as
module.<id>.<source string> and merged into translations for the configured language.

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

- head — document head, after module CSS;
- body_start — after opening body tag;
- before_content — before the main content block;
- after_content — after the main content block;
- body_end — at the end of body, after core and module scripts.

Template names use module_ui/<id>/<relative-path>, e.g. module_ui/example/components/status_panel.html. IDs must be
unique within the module. Paths must be relative .html paths without .., empty segments, or backslashes. A component
renders only when the module is enabled and the file exists inside its templates/ directory.

Templates use the normal Jinja request context and autoescaping. Avoid safe for user or event data. Templates are
trusted server-side code, not a sandbox. Loader paths are registered at app startup: changing the manifest or templates
requires an application restart. Enable/disable changes visibility without rebuilding the loader. current slots are global base-template slots, not page-specific camera/report/counter slots.

## Module routes

A module can expose its own Flask routes by declaring `"routes": "modules.<id>.routes:bp"` (or a factory function returning a `flask.Blueprint`) in `manifest.json`:

    # modules/example/routes.py
    from flask import Blueprint, jsonify
    from system.auth import login_required

    bp = Blueprint("example", __name__)

    @bp.route("/status", methods=["GET"])
    @login_required
    def status():
        return jsonify({"ok": True})

All module blueprints are mounted at startup under `/modules/<id>` (for example `/modules/example/status`) with an isolated blueprint name `module_<id>`. Requests to disabled modules automatically return `404`. Route handlers must explicitly apply authentication (`@login_required` or `@api_key_required`) and avoid `/modules/<id>/assets/...`, which is reserved for declared static assets. Changes to `routes` require an application restart.

## Installation and operation

1. Put the module in modules/<id>/; match folder name and manifest ID.
2. Install optional dependencies in CVCounter's Python environment:
   pip install -r modules/<id>/requirements.txt
3. Restart CVCounter to refresh discovery and template loaders.
4. Check GET /api/v1/modules, enable the module, then explicitly start it.

The bundled license-plate module (`modules/license_plate/`) is the built-in reference implementation. Its dependencies are installed with:
`pip install -r modules/license_plate/requirements.txt`.
The CPU backend uses `fast-alpr[onnx]`; GPU use requires compatible ONNX Runtime GPU and `fast-alpr[onnx-gpu]`.

Enable persists permission; Start launches; Stop leaves enabled; Disable stops and persists disabled state. Settings are
retained. Changes to Python code, dependencies, manifest, or templates require app restart. Changes to a running
worker's settings generally require stop/start to rebuild its context.

## REST API

All endpoints are under /api/v1 and require an API key. Read role is required for GET; admin role for POST lifecycle
actions.

| Method | Endpoint              | Role  | Purpose                                       |
|--------|-----------------------|-------|-----------------------------------------------|
| GET    | /modules              | read  | List discovered modules and states.           |
| GET    | /modules/{id}         | read  | Metadata, settings-schema error, frame stats. |
| GET    | /modules/events       | read  | Recent events by ID cursor.                   |
| GET    | /modules/frames/stats | read  | Frame delivery/drop statistics.               |
| POST   | /modules/{id}/enable  | admin | Persist enablement.                           |
| POST   | /modules/{id}/disable | admin | Stop and persist disablement.                 |
| POST   | /modules/{id}/start   | admin | Start enabled module.                         |
| POST   | /modules/{id}/stop    | admin | Stop module.                                  |
| POST   | /modules/{id}/restart | admin | Restart enabled module.                       |

Examples:

    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules/example/enable
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules/example/start
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules/example/stop
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules/example/disable
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" "http://127.0.0.1:5000/api/v1/modules/events?after_id=0&limit=100"
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/modules/frames/stats

Events accepts `after_id` (non-negative integer) and `limit` (1–500, default 100). Stop/restart accept optional JSON `{"timeout": 5}`; timeout is 0–60 seconds.

## Testing and troubleshooting

Before release, test manifest validation, entry-point imports, optional dependencies, all assets/templates, settings defaults and overrides, cooperative stop, missing/malformed frames, inference failures, slow consumers, event serialization, and disable behavior.

| Symptom             | Check                                                                                               |
|---------------------|-----------------------------------------------------------------------------------------------------|
| Not listed          | Manifest JSON, folder/ID match, API version, discovery logs, duplicate IDs.                         |
| Cannot enable       | Settings schema and config value types.                                                             |
| Enabled but stopped | Start explicitly; inspect status and worker events.                                                 |
| Worker exits        | Entry point, imports, dependencies, traceback.                                                      |
| No frames           | Frame capability, running state, active camera stream, camera allow-list and camera enable setting. |
| UI missing          | Module enabled, manifest declaration, placement, exact path, app restart.                           |
| Asset missing       | Manifest allow-list, file path, enabled state, browser cache.                                       |

## Security and performance

Install only trusted modules; Python code runs with application OS permissions. Process mode is not a sandbox. Declared
assets are public. Validate external input and event payloads. Keep events small and JSON-compatible; event history is
bounded and non-durable. Treat frames as read-only, do not retain them indefinitely, and do not open duplicate camera
streams. Keep thread workers cooperative. Bound queues and inference rates so a slow module drops work rather than
stalling counting. Namespace CSS, JS, translations, component IDs, and template paths.
