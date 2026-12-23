# Runtime API: workers, frames, events, and Host API

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](runtime_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](runtime.md) · [🇷🇺 Русская версия](runtime_ru.md)

## 🔄 Worker contract

The `entrypoint` creates an object implementing:

```python
run(stop_event, emit)
```

Optional hooks are `initialize(context)`, `stop()`, and `shutdown()`.

Recommended pattern:

```python
import queue

class ExampleExtension:
    def initialize(self, context):
        self.context = context
        self.host = context.host

    def run(self, stop_event, emit):
        frames = self.context.frames
        while not stop_event.is_set():
            if frames is None:
                stop_event.wait(0.25)
                continue
            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                continue
            emit({
                "type": "frame_processed",
                "camera_id": packet.camera_id,
                "sequence": packet.sequence
            })

    def stop(self):
        pass

    def shutdown(self):
        pass
```

Avoid unbounded blocking operations. Check `stop_event` regularly.

## 📌 ExtensionContext

| Field | Purpose |
|---|---|
| `extension_id` | Extension identifier. |
| `config` | Global worker settings resolved at start. |
| `camera_settings` | Camera settings after defaults and overrides are merged. |
| `frames` | FramePacket queue or `None`. |
| `data_dir` | Absolute path to the extension's private data directory (`<data_root>/<id>`, default `storage/extensions/<id>`). Created before the worker starts. |
| `app_version` | CVCounter application version string. |
| `host` | `HostClient` instance for the Extension Host API (or `None` when no host channel is available). |

The context is serialized for process execution without `host`; the worker creates its own client for the IPC channels. Do not put Flask objects, ORM sessions, capture handles, or other process-local resources in it.

## 📡 Host API (`context.host`)

`context.host` is a synchronous request/response client plus a pushed-event queue. Requests are serialized per worker and default to a 5-second timeout. Failed or unknown calls raise `HostError`.

| Method | Capability | Purpose |
|---|---|---|
| `host.info()` | none | Returns `extension_id`, `app_version`, `data_dir`, and declared `capabilities`. |
| `host.get_config()` | none | Returns `{"config": {...}, "camera_settings": {...}}` with the latest saved values. |
| `host.request(method, params)` | depends | Low-level call used by all helpers; raises `HostError` on error/unknown method. |
| `host.storage_get(key)` | `storage` | Read a JSON value from the extension's namespaced storage (`data_dir/kv/<key>.json`), or `None`. |
| `host.storage_set(key, value)` | `storage` | Atomically persist a JSON-compatible value (max 256 KB). |
| `host.storage_delete(key)` | `storage` | Delete a stored value; returns `True` if it existed. |
| `host.subscribe(*names)` | `events:subscribe` | Subscribe to EventBus names or patterns (up to 64 patterns). Returns the normalized list. |
| `host.unsubscribe()` | `events:subscribe` | Remove all EventBus subscriptions for this worker. |
| `host.poll_events(limit=100)` | none | Drain already pushed events without blocking. |
| `host.wait_event(timeout=0.5)` | none | Wait for one pushed event; returns `None` on timeout. |
| `host.log(level, message, **fields)` | none | Send a non-blocking log record to the core application logger. Levels: `debug`, `info`, `warning`, `error`. |

Capabilities are guardrails for trusted extension code, not a sandbox. Calling a method whose capability is not declared fails with an error such as `Capability 'storage' is required for host method 'storage.get'`.

Storage rules:

- Keys must match `^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`; path traversal is rejected.
- Values must be JSON-serializable without `NaN`/`Infinity` and fit within 256 KB.
- Storage is local to the extension ID under its `data_dir`.

## 🎞️ FramePacket

| Field | Description |
|---|---|
| `camera_id` | Camera ID. |
| `sequence` | Delivered-frame sequence for the camera. |
| `timestamp` | Source timestamp. |
| `frame` | NumPy BGR snapshot. |
| `frame_type` | Currently `source`. |
| `metadata` | Small additional data. |

Treat `frame` as immutable. Copy it before modification and do not retain frames longer than necessary.

## 🎞️ Frame subscriptions

Declare one of these capabilities: `frame_consumer`, `video_processor`, `detection`, `recognition`.

Subscription options live under `extensions.<id>.frames`:

| Key | Default | Allowed value |
|---|---:|---|
| `queue_size` | 2 | integer 1–64; for `latest` the queue gets one slot per subscribed camera (this value is used when the camera list is unrestricted) |
| `max_fps` | `process_fps` × active cameras | number 0–120; 0 disables the limit; an explicit value is a total budget for all cameras |
| `cameras` | null | list of camera IDs or no restriction |

FrameBroker accepts a reference to the source frame in the camera loop, then copies and dispatches it from a separate dispatcher thread. This keeps frame copying and IPC out of the counting loop.

### Important latest/all behavior

Both policies use bounded queues. `latest` gives every camera its own slot and keeps at most one unread frame per camera: while a camera's previous frame is still queued, newer frames from that camera are dropped. A full queue drops the incoming frame and increments the dropped counter; it does not evict the already queued frame. `all` is not guaranteed delivery of every frame either: incoming frames are dropped when the queue is full.

When `max_fps` is not configured, the broker budget is `process_fps` multiplied by the number of cameras that feed the subscription, so each camera keeps its intended rate. An explicit `max_fps` is a shared total, so with several cameras divide it between them.

If a worker is slower than the source, limit `max_fps`, reduce inference time, or choose an appropriate queue size.

## 📡 Events and Host API

### Publishing events

```python
emit({
    "type": "plate_recognized",
    "camera_id": "camera_1",
    "confidence": 0.94,
    "field_values": {"plate": "A123BC"}
})
```

A worker passes an event dictionary to `emit()`. The `type` value becomes the event-name suffix; all remaining keys become the event `payload`. If `type` is omitted, the runner uses `message`.

Extension events are namespaced as `extension.<extension_id>.<type>`, for example `extension.webhook_demo.status`.

Workers can declare their event contract in the manifest under `contributes.events` (`publishes` / `subscribes`). The declaration is metadata for discoverability and validation; Host API subscriptions are still requested at runtime with `host.subscribe(...)` and enforced by the `events:subscribe` capability.

The worker IPC event queue is bounded to 256 messages. `emit()` is non-blocking; when the queue is full, the message is silently dropped. Events are suitable for notifications and UI updates, not guaranteed persistence of critical business records.

Payloads must be JSON-serializable. Do not send NumPy arrays, images, models, file handles, or large binary data.

EventBus keeps a bounded in-memory history (1,000 events by default) and limits payloads to 65,536 UTF-8 bytes. History is not persisted across restarts; this is not a durable queue or guaranteed delivery mechanism.

### Subscribing from a worker

With the `events:subscribe` capability:

```python
def initialize(self, context):
    self.host = context.host

def run(self, stop_event, emit):
    self.host.subscribe("counter.*", "camera.stopped")
    while not stop_event.is_set():
        event = self.host.wait_event(timeout=0.25)
        if event is None:
            continue
        emit({"type": "seen", "event_name": event["name"]})
```

- Subscription names may be exact names or patterns with `*` (for example `counter.*`). Only a trailing `.*` wildcard is accepted by the manifest `subscribes` convention; runtime subscription patterns use dot-separated names.
- Matching events are pushed into a bounded per-worker queue (256 events). Push is best-effort: events are dropped when the queue is full.
- Worker logs sent via `host.log(...)` are forwarded to the core logger and are not published as EventBus events.

### Core event catalog

Core events are low-frequency notifications. Frame delivery never goes through EventBus.

| Event | Payload highlights |
|---|---|
| `counter.saved` | `camera_id`, `location`, `correct_count`, `defect_count`, `custom_fields` |
| `counter.reset` | `camera_id`, `location` |
| `counter.reset_current` | `camera_id`, `location` |
| `camera.started` | `camera_id`, `location` |
| `camera.stopped` | `camera_id`, `location` |
| `settings.changed` | `scope` (`global` or `camera`), and `camera_id`/`location` for camera scope |

`settings.changed` never carries secret values; call `host.get_config()` to read fresh settings.

## 🖥️ Server-side counter fields

Extensions can declare counter fields with `persist: "event"`. Those fields are hidden from the operator form and populated on the server from matching extension events. See [Settings](settings.md#counter_fields--counter-form-inputs) for the exact merge, TTL, and consumption rules.

## 🔄 Lifecycle

States: `discovered`, `disabled`, `stopped`, `starting`, `running`, `stopping`, and `failed`.

Shutdown is cooperative. A process is terminated after its timeout. A thread cannot be safely force-stopped, so the worker must exit by itself. Worker stop clears its Host API subscriptions and pending captured counter-field values.

See the [main guide](../extensions.md#13-lifecycle-rest-api) for REST lifecycle endpoints.


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](runtime_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
