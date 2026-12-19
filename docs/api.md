# 🔌 CVCounterWEB — REST API v1 Documentation

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![API](https://img.shields.io/badge/API-REST_v1-458a7b.svg)](api_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](api_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇬🇧 English version](api.md) · [🇷🇺 Русская версия](api_ru.md)

CVCounterWEB provides a secure, versioned HTTP REST API under the `/api/v1/` prefix for headless integration, remote
automation, robotics, CRM, ERP, and external monitoring systems.

---

## 📚 Table of Contents

- [🔐 Authentication & Security](#-1-authentication--security)
- [📦 Standard Response Format](#-2-standard-response-format)
- [🔌 Endpoints](#-3-endpoints)
- [📖 Related documentation](#-related-documentation)

---

## 🔐 1. Authentication & Security

All requests to `/api/v1/*` require an active API key passed in either of the following HTTP headers:

```http
X-API-Key: cvc_adm_example1234567890abcdef
```

*or*

```http
Authorization: Bearer cvc_adm_example1234567890abcdef
```

### Access Roles & Permissions

API keys can have one of three hierarchical roles:

| Role    | Hierarchy | Allowed Operations                                                                                                 |
|---------|-----------|--------------------------------------------------------------------------------------------------------------------|
| `read`  | Level 1   | Read counter metrics, inspect locations, download JPEG snapshots, query reports, view system health, and read extension state. |
| `write` | Level 2   | All `read` capabilities + control counter states (`start`, `stop`, `pause`, `reset`, `save` counts).               |
| `admin` | Level 3   | All `write` capabilities + delete saved reports and control extensions (enable, disable, start, stop, restart). API keys are managed in the web settings, not through this API. |

API keys can be generated, viewed (masked), and revoked at any time via the **Settings -> API** panel in the web
interface, or directly in `config/config.json`.

---

## 📦 2. Standard Response Format

All JSON endpoints return a consistent envelope structure:

### Success Response (`200 OK`)

```json
{
    "success": true,
    "data": {
        ...
    }
}
```

### Error Response (`4xx` / `5xx`)

```json
{
    "success": false,
    "error": {
        "code": "unauthorized",
        "message": "Missing API key. Provide via 'X-API-Key' or 'Authorization: Bearer <key>'"
    }
}
```

Common error codes:

- `unauthorized` (`401`): Missing, invalid, or disabled API key.
- `forbidden` (`403`): The API key does not have the required permission level for this action.
- `not_found` (`404`): The requested counter, report, or resource does not exist.
- `bad_request` (`400`): Missing parameters or invalid operation.
- `internal_server_error` (`500`): Unexpected server failure.

---

## 🔌 3. Endpoints

### 🖥️ 3.1 System (`/api/v1/system`)

#### Check System Health

- **Method:** `GET`
- **Path:** `/api/v1/system/health`
- **Required Role:** `read`
- **Description:** Returns health status of database, active counter threads, and server uptime.

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/system/health
```

**Example Response:**

```json
{
    "success": true,
    "data": {
        "status": "healthy",
        "database": "connected",
        "active_counters_count": 1,
        "total_counters_count": 2,
        "uptime_seconds": 3600
    }
}
```

---

#### System & Hardware Info

- **Method:** `GET`
- **Path:** `/api/v1/system/info`
- **Required Role:** `read`
- **Description:** Returns hardware specs, GPU/CUDA details, and PyTorch runtime versions.

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/system/info
```

---

### 🎯 3.2 Counters (`/api/v1/counters`)

#### List All Counters

- **Method:** `GET`
- **Path:** `/api/v1/counters`
- **Required Role:** `read`
- **Description:** Lists all configured detection locations, runtime statuses (`running`, `paused`, `collection`,
  `stopped`), and live metrics.

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters
```

**Example Response:**

```json
{
    "success": true,
    "data": [
        {
            "id": "cam_entrance",
            "name": "Main Entrance",
            "status": "running",
            "video_source": "rtsp://admin:••••••••@192.168.1.100:554/stream",
            "weights": "config/ultralytics/models/yolov8n.pt",
            "counts": {
                "total": 142,
                "current": 142,
                "defect": 0,
                "correct": 0,
                "pending_defect": 0,
                "pending_correct": 0,
                "by_class": [
                    {
                        "class_id": 0,
                        "name": "person",
                        "total": 142,
                        "current": 142
                    }
                ]
            }
        }
    ]
}
```

---

#### Get Single Counter Detail

- **Method:** `GET`
- **Path:** `/api/v1/counters/{location}`
- **Required Role:** `read`
- **Description:** Detailed status, counting areas, and performance metrics for a specific counter.

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance
```

---

#### Start Counter

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/start`
- **Required Role:** `write`
- **Description:** Starts video capture, tracking, and YOLO inference for the location.

**Example Request:**

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/start
```

---

#### Pause / Resume Counter

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/pause`
- **Required Role:** `write`
- **Payload (Optional):**
  ```json
  {"action": "pause"}
  ```
  *(Pass `"pause"`, `"resume"`, or omit to toggle state)*

**Example Request:**

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"action": "pause"}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/pause
```

---

#### Reset Counter

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/reset`
- **Required Role:** `write`
- **Description:** Resets total and class counts to 0 for a running counter.

**Example Request:**

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/reset
```

---

#### Complete Batch & Reset Current Counts

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/batch/new` *(alias: `/api/v1/counters/{location}/reset-current`)*
- **Required Role:** `write`
- **Description:** Completes the current production batch: persists batch metrics and class breakdown into the database
  parts table (with optional manual corrections/defects) and resets the current batch counter to 0, while keeping the
  total session counter running. Ideal for MES, SCADA, and PLC conveyor line automation.
- **Payload (Optional):**
  ```json
  {
    "correct_count": 0,
    "defect_count": 0
  }
  ```

**Example Request:**

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"defect_count": 1, "correct_count": 0}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/batch/new
```

**Example Response:**

```json
{
    "success": true,
    "data": {
        "id": "cam_entrance",
        "batch_completed": true,
        "counts": {
            "total": 150,
            "current": 0,
            "defect": 1,
            "correct": 0,
            "by_class": []
        }
    }
}
```

---

#### Save Report

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/save`
- **Required Role:** `write`
- **Description:** Commits current counts to a saved database report.
- **Payload (Optional):**
  ```json
  {
    "correct_count": 0,
    "defect_count": 0,
    "custom_fields": {
      "shift": "Morning",
      "operator": "John Doe"
    }
  }
  ```

**Example Request:**

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"defect_count": 2, "custom_fields": {"operator": "Alex"}}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/save
```

---

#### Stop Counter

- **Method:** `POST`
- **Path:** `/api/v1/counters/{location}/stop`
- **Required Role:** `write`
- **Description:** Stops background video stream and frees GPU/CPU resources.

**Example Request:**

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/stop
```

---

#### Capture Snapshot

- **Method:** `GET`
- **Path:** `/api/v1/counters/{location}/snapshot`
- **Required Role:** `read`
- **Query Parameters:**
    - `annotated`: `true` or `false` (default: `false`). When `true` and the counter is running, returns frame with
      detected bounding boxes and tracking polygons.
    - `quality`: JPEG compression quality from `1` to `100` (default: `85`).
- **Response:** Raw binary image with `Content-Type: image/jpeg`.

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/snapshot?annotated=true \
  --output snapshot.jpg
```

---

### 📊 3.3 Reports (`/api/v1/reports`)

#### List Reports

- **Method:** `GET`
- **Path:** `/api/v1/reports`
- **Required Role:** `read`
- **Query Parameters:**
    - `location`: filter by camera location (optional)
    - `active`: filter by active state (`true` or `false`, optional)
    - `limit`: items per page (default: `20`, max: `100`)
    - `offset`: page offset (default: `0`)

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" "http://127.0.0.1:8080/api/v1/reports?limit=10&location=cam_entrance"
```

**Example Response:**

```json
{
    "success": true,
    "data": {
        "total": 42,
        "limit": 10,
        "offset": 0,
        "items": [
            {
                "id": 15,
                "location": "cam_entrance",
                "total_count": 250,
                "source_count": 250,
                "defects_count": 4,
                "correct_count": 0,
                "custom_fields": {
                    "operator": "Alex"
                },
                "class_counts": [
                    {
                        "class_id": 0,
                        "name": "person",
                        "total": 250
                    }
                ],
                "active": false,
                "created_at": "2026-10-20T08:00:00",
                "updated_at": "2026-10-20T08:30:00"
            }
        ]
    }
}
```

---

#### Get Report Details

- **Method:** `GET`
- **Path:** `/api/v1/reports/{report_id}`
- **Required Role:** `read`

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/reports/15
```

---

#### Delete Report

- **Method:** `DELETE`
- **Path:** `/api/v1/reports/{report_id}`
- **Required Role:** `admin`
- **Description:** Permanently deletes a saved count session from the database.

**Example Request:**

```bash
curl -X DELETE -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/reports/15
```

---

### 🧩 3.4 Extensions (`/api/v1/extensions`)

Extension lifecycle. `read` can inspect state and events. `admin` can change it. Enable persists
`extensions.<id>.enabled` and starts the worker. Disable stops the worker and then persists the disabled state.
Enabled extensions also start when the application starts and when a counter starts. Start and restart return `202`.
Stop and restart accept optional JSON `{"timeout": 5}` with `timeout` from 0 to 60 seconds. If disable cannot stop the
worker in time, the response is `409` and the enabled flag stays unchanged.

The default server port is `8080`.

| Method | Path                                | Role  | Purpose                                              |
|--------|-------------------------------------|-------|------------------------------------------------------|
| `GET`  | `/api/v1/extensions`                | read  | Discovered extensions and runtime state              |
| `GET`  | `/api/v1/extensions/{id}`           | read  | Metadata, settings-schema error, frame stats         |
| `GET`  | `/api/v1/extensions/events`         | read  | Recent events. `after_id` ≥ 0, `limit` 1–500 (default 100) |
| `GET`  | `/api/v1/extensions/frames/stats`   | read  | Frame delivery and drop counters                     |
| `POST` | `/api/v1/extensions/{id}/enable`    | admin | Persist enabled state and start the worker           |
| `POST` | `/api/v1/extensions/{id}/disable`   | admin | Stop and persist disabled state                      |
| `POST` | `/api/v1/extensions/{id}/start`     | admin | Start an enabled extension that is not running       |
| `POST` | `/api/v1/extensions/{id}/stop`      | admin | Cooperative stop                                     |
| `POST` | `/api/v1/extensions/{id}/restart`   | admin | Stop and start an enabled extension                  |

**Example Request:**

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/extensions
curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/license_plate/enable
# Use /start only to start an extension that is enabled but currently stopped.
```

Development guide: [`extensions.md`](extensions.md). The session-only status used by System Information is
`GET /settings/api/extensions/status` and is not part of this API.


---

## 📖 Related documentation

- [Extensions Development Guide](extensions.md)
- [Telemetry API](telemetry_api.md) · [Russian version](telemetry_api_ru.md)
- [Documentation home](README.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
