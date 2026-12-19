# Runtime API: workers, frames, and events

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
| `config` | Global worker settings. |
| `camera_settings` | Camera settings after defaults and overrides are merged. |
| `frames` | FramePacket queue or `None`. |
| `data_dir` | Reserved by the contract; not currently populated by the manager. |
| `app_version` | Reserved by the contract; not currently populated by the manager. |

The context is serialized for process execution. Do not put Flask objects, ORM sessions, capture handles, or other process-local resources in it.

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
| `queue_size` | 2 | integer 1–64; forced to 1 for `latest` |
| `max_fps` | 0 or process_fps | number 0–120; 0 disables the limit |
| `cameras` | null | list of camera IDs or no restriction |

FrameBroker accepts a reference to the source frame in the camera loop, then copies and dispatches it from a separate dispatcher thread. This keeps frame copying and IPC out of the counting loop.

### Important latest/all behavior

Both policies use bounded queues. `latest` sets capacity to 1. When a queue is full, the current implementation skips the incoming frame and increments the dropped counter; it does not evict the already queued frame. `all` is not guaranteed delivery of every frame either: incoming frames are dropped when the queue is full.

If a worker is slower than the source, limit `max_fps`, reduce inference time, or choose an appropriate queue size.

## 📡 Events

Publish:

```python
emit({
    "type": "object_detected",
    "camera_id": "camera_1",
    "confidence": 0.94,
    "field_values": {"label": "car"}
})
```

A worker passes an event dictionary to `emit()`. The `type` value becomes the event-name suffix; all remaining keys become the event `payload`. For example, `{"type":"object_detected","camera_id":"cam_1","count":3}` becomes an event named `extension.object_detected` with payload `{"camera_id":"cam_1","count":3}`. If `type` is omitted, the runner uses `message`.

The worker IPC event queue is bounded to 256 messages. `emit()` is non-blocking; when the queue is full, the message is silently dropped. Events are suitable for notifications and UI updates, not guaranteed persistence of critical business records.

The event name becomes `extension.object_detected`. Payloads must be JSON-serializable. Do not send NumPy arrays, images, models, file handles, or large binary data.

EventBus keeps a bounded in-memory history (1,000 events by default) and limits payloads to 65,536 UTF-8 bytes. History is not persisted across restarts; this is not a durable queue or guaranteed delivery mechanism.

## 🔄 Lifecycle

States: `discovered`, `disabled`, `stopped`, `starting`, `running`, `stopping`, and `failed`.

Shutdown is cooperative. A process is terminated after its timeout. A thread cannot be safely force-stopped, so the worker must exit by itself.

See the [main guide](../extensions.md#13-lifecycle-rest-api) for REST lifecycle endpoints.


---

## 📚 Related documentation

- [Main guide](../extensions.md)
- [Other language version](runtime_ru.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
