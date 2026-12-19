# 🔌 CVCounter — REST API v1

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![API](https://img.shields.io/badge/API-REST_v1-458a7b.svg)](api.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](api.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇷🇺 Русская версия](api_ru.md) · [🇬🇧 English version](api.md)

> Программный интерфейс CVCounter для интеграции с внешними приложениями, системами автоматизации, CRM/ERP, робототехникой и платформами мониторинга.

---

## 📚 Содержание

- [🔐 Аутентификация и безопасность](#-аутентификация-и-безопасность)
- [📦 Формат ответов](#-формат-ответов)
- [🔌 Endpoints](#-endpoints)
  - [Система](#-система-apiv1system)
  - [Счётчики](#-счётчики-apiv1counters)
  - [Отчёты](#-отчёты-apiv1reports)
  - [Расширения](#-расширения-apiv1extensions)
- [📖 Связанные документы](#-связанные-документы)

---

## 🔐 Аутентификация и безопасность

Все запросы к `/api/v1/*` должны содержать действующий API-ключ. Его можно передать одним из двух способов.

Заголовок `X-API-Key`:

```http
X-API-Key: YOUR_API_KEY
```

Или заголовок `Authorization` с Bearer-токеном:

```http
Authorization: Bearer YOUR_API_KEY
```

### Роли и права доступа

API-ключи имеют одну из трёх иерархических ролей:

| Роль | Уровень | Разрешённые операции |
|---|---:|---|
| `read` | 1 | Чтение метрик счётчиков, просмотр точек и состояния системы, получение JPEG-снимков, запросы к отчётам и чтение состояния расширений. |
| `write` | 2 | Все права `read` и управление счётчиками: запуск, остановка, пауза, сброс и сохранение подсчётов. |
| `admin` | 3 | Все права `write`, удаление сохранённых отчётов и управление жизненным циклом расширений: включение, отключение, запуск, остановка и перезапуск. |

API-ключи можно создавать, просматривать в маскированном виде и отзывать через **Настройки → API** в веб-интерфейсе либо непосредственно в `config/config.json`. Управление самими API-ключами через REST API не предусмотрено.

---

## 📦 Формат ответов

JSON-endpoint'ы используют единый формат ответа.

### Успешный ответ (`200 OK`)

```json
{
    "success": true,
    "data": {
        ...
    }
}
```

### Ответ с ошибкой (`4xx` / `5xx`)

```json
{
    "success": false,
    "error": {
        "code": "unauthorized",
        "message": "Missing API key"
    }
}
```

Основные коды ошибок:

- `unauthorized` (`401`) — API-ключ отсутствует, недействителен или отключён.
- `forbidden` (`403`) — у ключа недостаточно прав для выполнения операции.
- `not_found` (`404`) — запрошенный счётчик, отчёт или другой ресурс не существует.
- `bad_request` (`400`) — отсутствуют обязательные параметры или передана недопустимая операция.
- `internal_server_error` (`500`) — непредвиденная ошибка на стороне сервера.

---

## 🔌 Endpoints

### 🖥️ Система (`/api/v1/system`)

#### Проверка состояния системы

- **Метод:** `GET`
- **Путь:** `/api/v1/system/health`
- **Минимальная роль:** `read`
- **Описание:** возвращает состояние базы данных, количество активных потоков счётчиков и время работы сервера.

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/system/health
```

Пример ответа:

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

#### Информация о системе и оборудовании

- **Метод:** `GET`
- **Путь:** `/api/v1/system/info`
- **Минимальная роль:** `read`
- **Описание:** возвращает сведения об оборудовании, GPU/CUDA и версиях runtime PyTorch.

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/system/info
```

---

### 🎯 Счётчики (`/api/v1/counters`)

#### Получить список всех счётчиков

- **Метод:** `GET`
- **Путь:** `/api/v1/counters`
- **Минимальная роль:** `read`
- **Описание:** возвращает список настроенных точек детекции, состояния runtime (`running`, `paused`, `collection`, `stopped`) и текущие метрики.

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters
```

Пример ответа:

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

#### Получить сведения об одном счётчике

- **Метод:** `GET`
- **Путь:** `/api/v1/counters/{location}`
- **Минимальная роль:** `read`
- **Описание:** возвращает подробное состояние счётчика, зоны подсчёта и метрики производительности.

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance
```

#### Запустить счётчик

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/start`
- **Минимальная роль:** `write`
- **Описание:** запускает захват видеопотока, трекинг и инференс для указанной точки.

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/start
```

#### Поставить счётчик на паузу или возобновить работу

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/pause`
- **Минимальная роль:** `write`
- **Тело запроса:** необязательное JSON-тело с полем `action`.

Допустимые значения: `pause` — поставить на паузу, `resume` — возобновить работу. Если поле не передано, состояние переключается.

```json
{"action": "pause"}
```

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"action": "pause"}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/pause
```

#### Сбросить счётчик

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/reset`
- **Минимальная роль:** `write`
- **Описание:** сбрасывает общее количество и счётчики по классам для работающего счётчика.

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/reset
```

#### Завершить партию и сбросить текущий подсчёт

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/batch/new`
- **Альтернативный путь:** `/api/v1/counters/{location}/reset-current`
- **Минимальная роль:** `write`
- **Описание:** завершает текущую производственную партию: сохраняет метрики партии и разбивку по классам в таблицу `parts`, учитывая переданные ручные корректировки и дефекты, затем сбрасывает счётчик текущей партии в 0. Общий счётчик сессии продолжает работать. Подходит для интеграции с MES, SCADA и автоматикой производственных линий (PLC).

Необязательное тело запроса:

```json
{
    "correct_count": 0,
    "defect_count": 0
}
```

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"defect_count": 1, "correct_count": 0}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/batch/new
```

Пример ответа:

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

#### Сохранить отчёт

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/save`
- **Минимальная роль:** `write`
- **Описание:** сохраняет текущие значения подсчёта в отчёт базы данных.

Необязательное тело запроса:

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

```bash
curl -X POST \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"defect_count": 2, "custom_fields": {"operator": "Alex"}}' \
  http://127.0.0.1:8080/api/v1/counters/cam_entrance/save
```

#### Остановить счётчик

- **Метод:** `POST`
- **Путь:** `/api/v1/counters/{location}/stop`
- **Минимальная роль:** `write`
- **Описание:** останавливает фоновый видеопоток и освобождает ресурсы CPU/GPU.

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/counters/cam_entrance/stop
```

#### Получить снимок с камеры

- **Метод:** `GET`
- **Путь:** `/api/v1/counters/{location}/snapshot`
- **Минимальная роль:** `read`
- **Параметры строки запроса:**
  - `annotated`: `true` или `false`, по умолчанию `false`. Если передать `true` и счётчик запущен, изображение будет содержать bounding boxes обнаруженных объектов и полигоны зон трекинга.
  - `quality`: качество JPEG от `1` до `100`, по умолчанию `85`.
- **Ответ:** бинарные данные изображения с заголовком `Content-Type: image/jpeg`.

```bash
curl -H "X-API-Key: YOUR_API_KEY" \
  "http://127.0.0.1:8080/api/v1/counters/cam_entrance/snapshot?annotated=true" \
  --output snapshot.jpg
```

---

### 📊 Отчёты (`/api/v1/reports`)

#### Получить список отчётов

- **Метод:** `GET`
- **Путь:** `/api/v1/reports`
- **Минимальная роль:** `read`
- **Параметры строки запроса:**
  - `location` — фильтр по точке/камере (необязательно).
  - `active` — фильтр по активности отчёта: `true` или `false` (необязательно).
  - `limit` — количество элементов на странице, по умолчанию `20`, максимум `100`.
  - `offset` — смещение выборки, по умолчанию `0`.

```bash
curl -H "X-API-Key: YOUR_API_KEY" "http://127.0.0.1:8080/api/v1/reports?limit=10&location=cam_entrance"
```

Пример ответа:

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

#### Получить подробности отчёта

- **Метод:** `GET`
- **Путь:** `/api/v1/reports/{report_id}`
- **Минимальная роль:** `read`

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/reports/15
```

#### Удалить отчёт

- **Метод:** `DELETE`
- **Путь:** `/api/v1/reports/{report_id}`
- **Минимальная роль:** `admin`
- **Описание:** безвозвратно удаляет сохранённую сессию подсчёта из базы данных.

```bash
curl -X DELETE -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/reports/15
```

---

### 🧩 Расширения (`/api/v1/extensions`)

Этот раздел API управляет жизненным циклом расширений. Роль `read` позволяет просматривать состояние и события. Роль `admin` позволяет изменять состояние.

- `enable` сохраняет `extensions.<id>.enabled = true` и запускает worker.
- `disable` останавливает worker, а затем сохраняет отключённое состояние.
- Включённые расширения также запускаются при старте приложения и при запуске счётчика.
- `start` и `restart` возвращают HTTP `202`.
- Для `stop` и `restart` можно передать необязательное JSON-тело `{"timeout": 5}`, где `timeout` находится в диапазоне от 0 до 60 секунд.
- Если при отключении worker не удаётся остановить за отведённое время, API возвращает `409`, а флаг включения остаётся без изменений.

Порт сервера по умолчанию — `8080`.

| Метод | Путь | Роль | Назначение |
|---|---|---|---|
| `GET` | `/api/v1/extensions` | read | Список обнаруженных расширений и их runtime-состояние. |
| `GET` | `/api/v1/extensions/{id}` | read | Метаданные, ошибка схемы настроек и статистика кадров. |
| `GET` | `/api/v1/extensions/events` | read | Последние события. `after_id` ≥ 0, `limit` от 1 до 500 (по умолчанию 100). |
| `GET` | `/api/v1/extensions/frames/stats` | read | Статистика доставки кадров и их потерь. |
| `POST` | `/api/v1/extensions/{id}/enable` | admin | Сохранить включённое состояние и запустить worker. |
| `POST` | `/api/v1/extensions/{id}/disable` | admin | Остановить worker и сохранить отключённое состояние. |
| `POST` | `/api/v1/extensions/{id}/start` | admin | Запустить включённое расширение, которое сейчас остановлено. |
| `POST` | `/api/v1/extensions/{id}/stop` | admin | Запросить остановку worker. |
| `POST` | `/api/v1/extensions/{id}/restart` | admin | Остановить и снова запустить включённое расширение. |

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8080/api/v1/extensions
curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:8080/api/v1/extensions/license_plate/enable
# /start используйте только для повторного запуска включённого, но остановленного расширения.
```

Руководство для разработчиков: [Extensions](extensions_ru.md). Статус расширений, показываемый в разделе «Информация о системе» и действующий только в рамках текущей сессии, доступен по адресу `GET /settings/api/extensions/status` и не относится к REST API v1.

---

## 📖 Связанные документы

- [Руководство по разработке расширений](extensions_ru.md)
- [Telemetry API](telemetry_api_ru.md)
- [Главная страница документации](README_ru.md)
- [Репозиторий CVCounter](https://github.com/BespredeL/CVCounter)
