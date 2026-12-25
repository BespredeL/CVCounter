# 📡 CVCounter — API телеметрии

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Telemetry](https://img.shields.io/badge/Telemetry-Schema_v2-458a7b.svg)](telemetry_api.md)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](telemetry_api.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../LICENSE)

[🇷🇺 Русская версия](telemetry_api_ru.md) · [🇬🇧 English version](telemetry_api.md)

> Описание диагностических данных, которые клиент CVCounter может отправлять на настроенный HTTP endpoint, а также правил доставки, повторных попыток и защиты приватности.

---

## 📚 Содержание

- [📡 Обзор и настройки отправки](#-обзор-и-настройки-отправки)
- [📨 Формат HTTP-запроса](#-формат-http-запроса)
- [📦 Структура пакета](#-структура-пакета)
- [🧾 Типы событий](#-типы-событий)
- [🔁 Идемпотентность и повторная доставка](#-идемпотентность-и-повторная-доставка)
- [📬 Обработка HTTP-ответов](#-обработка-http-ответов)
- [🛡️ Приватность](#️-приватность)
- [🔏 Проверка HMAC-подписи](#-проверка-hmac-подписи)
- [⚙️ Настройки клиента](#️-настройки-клиента)
- [📖 Связанные документы](#-связанные-документы)

---

## 📡 Обзор и настройки отправки

Клиентский модуль CVCounter отправляет псевдонимизированные диагностические данные на указанный HTTP endpoint. Названия камер передаются как стабильные псевдонимы, а не как исходные подписи из настроек. Сторонние аналитические SDK не используются.

Endpoint клиента по умолчанию:

`https://bespredel.name/api/cvcounter/telemetry`

Автоматическая отправка включена по умолчанию (`telemetry.enabled: true`). Её можно отключить в настройках приложения или в `config.json`. Ручная отправка и загрузка JSON-файла доступны на странице `/system_info` (если в конфигурации включён раздел `users`, требуется авторизация в сессии).

---

## 📨 Формат HTTP-запроса

- **Метод:** `POST`
- **URL:** значение `telemetry.endpoint`
- **Тело:** JSON в кодировке UTF-8, схема пакета приведена ниже.
- **Заголовки:**
  - `Content-Type: application/json`
  - `Content-Encoding: gzip` — необязательный, если включено `telemetry.compress`.
  - `User-Agent: CVCounter/{app_version}`
  - `X-CVCounter-App-Version: {app_version}`
  - `X-CVCounter-Install-Id: {install_id}`
  - `X-CVCounter-Batch-Id: {hex}` — одинаковое значение при каждой повторной отправке того же набора событий.
  - `X-CVCounter-Signature: sha256={hex}` — передаётся только если задан `telemetry.hmac_secret`; содержит HMAC-SHA256 от исходного тела запроса (raw body).

---

## 📦 Структура пакета

```json
{
    "schema_version": 2,
    "sent_at": "2026-07-26T06:00:00Z",
    "install_id": "uuid",
    "app_version": "5.9.0",
    "mode": "auto|manual|replay",
    "system": {
        "python_version": "3.11.x",
        "platform": "...",
        "system": "Windows",
        "release": "...",
        "machine": "AMD64",
        "processor": "...",
        "cpu_count": 8,
        "app_version": "5.9.0",
        "py_torch_version": "...",
        "py_torch_cuda_available": true,
        "openvino_version": "...",
        "ram_total_mb": 16384,
        "ram_available_mb": 8192,
        "gpu_name": "...",
        "counters_count": 3,
        "counters_running": 1,
        "detector_backends": [
            "yolo"
        ]
    },
    "events": [
        {
            "id": "uuid",
            "ts": "2026-07-26T06:00:00Z",
            "type": "usage|error",
            "name": "app_started|counter_started|stream_lost|uncaught_exception|logged_error|...",
            "props": {},
            "error": {
                "type": "ValueError",
                "message": "...",
                "stack": "...",
                "fingerprint": "ValueError:<app>/system/core/counter_loop.py:run:a1b2c3d4",
                "module": "<app>/system/core/counter_loop.py:run",
                "count": 1,
                "first_ts": "2026-07-26T06:00:00Z",
                "last_ts": "2026-07-26T06:00:00Z"
            }
        }
    ],
    "meta": {
        "batch_id": "3f2a9c1d0b4e5a67",
        "dropped": 0,
        "dropped_window": 0,
        "dropped_by_reason": {},
        "uptime_sec": 3600
    }
}
```

### Счётчики потерянных событий

- `meta.dropped` — общее количество событий, отброшенных клиентом с момента запуска процесса. Причины: переполнение очереди в памяти, ротация дискового backlog или многократный отказ endpoint.
- `meta.dropped_window` — тот же счётчик, но сбрасывается в `0` после успешного принятия пакета endpoint'ом. Он помогает отличить текущую потерю данных от потерь, произошедших ранее.
- `meta.dropped_by_reason` — разбивка потерь по причинам (`queue_full`, `disk_eviction`, `quarantine`, `unreadable_record`, `spill_error`).

---

## 🧾 Типы событий (Schema v2)

| Имя | Тип | Когда возникает |
|---|---|---|
| `app_started` | usage | Фабрика приложения завершила инициализацию. |
| `app_stopped` | usage | Получен сигнал завершения приложения. |
| `app_heartbeat` | usage | Периодический сигнал активности/времени работы раз в 24 часа. |
| `server_restarting` | usage | Перезапуск сервера из UI. |
| `counter_started` | usage | Запущен счётчик. |
| `counter_stopped` | usage | Остановлен счётчик. |
| `counter_reset` | usage | Выполнен полный сброс счётчика. |
| `feature_usage_summary` | usage | Агрегированные счётчики действий (`reports_view`, `datasets_view`, `report_created`, `counter_batch_reset`, `api_counter_batch_reset`, `settings_saved`) за окно. |
| `stream_health_window` | usage | Агрегированная стабильность камеры (`lost_count`, `reconnect_count`, `reconnect_failures`, `downtime_sec`, `last_reason`). |
| `stream_lost` | usage | Немедленно отправляется только при критичном `reason: "reconnect_limit"` (остальные события складываются в `stream_health_window`). |
| `stream_performance` | usage | Агрегированный отчёт по FPS, задержке inference (`inf_p50_ms`, `inf_p95_ms`, `inf_max_ms`, `frame_p95_ms`), `device`, `imgsz`, `counted_objects`, `reid_matches`, `empty_frame_ratio`. |
| `resource_snapshot` | usage | Снимок ресурсов раз в час: `uptime_sec`, `rss_mb`, `rss_peak_mb`, `ram_avail_mb`, `ram_used_pct`, `disk_free_gb`, `db_size_mb`, `threads_count`, `vram_used_mb`/`vram_total_mb`. |
| `training_started` | usage | Запущено обучение модели (`dataset` псевдонимизирован, `provider`). |
| `training_finished` | usage | Обучение успешно завершено (`duration_sec`, `epochs`, `imgsz`, `device`, `task`, `provider`). |
| `training_cancelled` | usage | Обучение отменено пользователем. |
| `training_failed` | usage | Обучение завершилось ошибкой (`error_type`, `provider`, `task`, `epochs`, `imgsz`, `device`). |
| `model_exported` | usage | Завершён экспорт модели (`format`, `ok`, `duration_sec`, `error_type`). |
| `extension_event` | usage | Сбой запуска или падение расширения (`extension_id`, `action`, `error_type`). |
| `doctor_summary` | usage | Идентификаторы и статусы подсистем из System Doctor (в отдельном daemon-потоке при запуске и далее каждые 24 часа). |
| `delivery_failure` | usage | Endpoint отклонил каждый пакет три раза подряд. |
| `spill_failure` | usage | Очередь событий не удалось записать на диск, поэтому события были потеряны. |
| `startup_failed` | usage | `app.py` завершился с ошибкой до запуска сервера или во время запуска. |
| `user_feedback` | feedback | Асинхронный отчёт обратной связи от пользователя (`comment`, `email`, `logs`). |
| `uncaught_exception` | error | Перехваченное исключение с `fingerprint`, относительным `module` (`<app>/...`), `count`, `first_ts`, `last_ts`. |
| `logged_error` | error | Необработанное сообщение уровня `logger.error` (с агрегацией повторов). |
| `client_javascript_error` | error | Необработанное исключение или rejection в JS-коде браузера (сохраняет `page_path` без query string и структурированные `breadcrumbs`). |

---

## 🔁 Идемпотентность и повторная доставка

Доставка работает по модели **at-least-once** («как минимум один раз»). Клиент каждые 5 минут и при завершении процесса зеркалирует буфер из памяти в `queue.jsonl`. Поэтому возможна ситуация, когда пакет уже был подтверждён сервером, но после перезапуска или сбоя до очистки файла отправляется повторно. Пакеты из дисковой очереди получают `mode: "replay"` и могут содержать события, которые сервер уже получил.

На стороне приёмника необходимо выполнять дедупликацию:

1. Предпочтительный естественный ключ — `events[].id` (UUID события, не меняется при повторных отправках).
2. `meta.batch_id` / `X-CVCounter-Batch-Id` вычисляется по набору ID событий. Два пакета с одинаковым ID содержат тот же набор событий, поэтому весь пакет можно пропустить как дубликат.
3. Используйте счётчики с дедупликацией, а не стратегию last-write-wins: телеметрические события описывают факты в конкретный момент времени. Повторная доставка одного `events[].id` не должна повторно увеличивать агрегаты.

---

## 📬 Обработка HTTP-ответов

| Статус | Поведение клиента |
|---|---|
| `200`–`299` (предпочтительно `{"ok": true}`) | Успех: пакет удаляется из очереди, после чего сразу начинается повторная отправка backlog из `queue.jsonl`. |
| `413` | Ошибка размера: пакет сохраняется и повторяется частями, каждый раз делится пополам, пока не поместится. |
| Другие `4xx` (`400`, `401`, `422`) | Постоянная ошибка: пакет отправляется до 3 раз, затем перемещается в `quarantine.jsonl`, чтобы не блокировать очередь. |
| `429`, `5xx` или сетевая ошибка | Временная ошибка: пакет сохраняется в `queue.jsonl`, следующая попытка откладывается. Если сервер передал `Retry-After` (секунды или HTTP-date), клиент учитывает его; иначе задержка растёт по схеме 60 → 120 → 240 → 480 → 900 секунд (±20%) и сбрасывается после первого принятого пакета. |

Таймаут клиента задаётся параметром `telemetry.timeout_sec` и по умолчанию равен 10 секундам.

Неудачные автоматические пакеты дописываются в `storage/telemetry/queue.jsonl` (размер файла ограничен) и повторно отправляются при следующей отправке или сразу после перезапуска. За один проход повторной отправки обрабатывается не более 10 пакетов по `max_batch_size` событий каждый. Временная ошибка останавливает проход, не изменяя файл. Постоянная ошибка переносит записи в `storage/telemetry/quarantine.jsonl` (последние 200 записей), после чего обработка продолжается: один отклонённый пакет не блокирует остальные.

Записи очереди имеют вид `{"attempts": N, "event": {...}}`. События без обёртки, оставшиеся от предыдущих версий, читаются с `attempts: 1`.

Поток телеметрии продолжает работу при внутренних ошибках и может быть перезапущен при поступлении следующего события — не более 3 раз в минуту. Каждая попытка записывается в `storage/telemetry/delivery.jsonl` (последние 200 записей: время, режим, HTTP-статус, число событий, размер пакета, задержка и время следующей попытки). Последние пять попыток отображаются на странице «Информация о системе», поэтому недоступность endpoint можно диагностировать непосредственно на машине.

Клиент сохраняет кольцевой буфер последних событий в памяти для ручного экспорта даже при отключённой автоматической отправке. Ошибки телеметрии не передаются в цикл детекции и не должны останавливать подсчёт.

---

## 🛡️ Приватность

Клиент **никогда не отправляет**:

- RTSP-адреса и URL камер;
- видеокадры и записи;
- полный файл `config.json`;
- хеши пользовательских паролей;
- значения `secret_key` и HMAC-секрета в телах событий.

Сообщения и stack trace очищаются: URL, похожие на учётные данные фрагменты, а также подсказки путей Windows/POSIX/UNC маскируются.

Подписи камер **псевдонимизируются с солью `install_id`**. Значение `events[].props.location` (и `events[].props.dataset`), покидающее машину, вычисляется как `sha256(f"{install_id}:{label.strip().casefold()}")` с усечением до 8 шестнадцатеричных символов. Поэтому одна и та же камера сохраняет один псевдоним между пакетами, перезапусками и версиями на конкретной установке, но одинаковые подписи («Вход», «Main») не коррелируются между разными установками.

Соответствие псевдонима исходной подписи хранится на машине в `storage/telemetry/locations.json`. В отличие от отправляемого payload, локальный файл очереди, кольцевой буфер в памяти и JSON, скачиваемый со страницы `/system_info`, сохраняют читаемую подпись. Оператор может сопоставить псевдоним с камерой. Если злоумышленник получит и payload, и этот файл, он сможет восстановить исходные подписи.

---

## 🔏 Проверка HMAC-подписи

Если клиент настроен с непустым `telemetry.hmac_secret`, сервер может проверять подпись тела запроса:

```python
import hashlib
import hmac


def verify_signature(body: bytes, secret: str, header_value: str) -> bool:
    if not header_value.startswith('sha256='):
        return False
    expected = hmac.new(secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
    provided = header_value[len('sha256='):]
    return hmac.compare_digest(expected, provided)
```

Проверяйте подпись по исходным байтам тела запроса до JSON-декодирования. Если используется gzip, учитывайте, что подпись формируется от raw body, переданного клиентом.

---

## 🗄️ Рекомендации по хранению на сервере

- Используйте `install_id` (непрозрачный UUID клиента) как идентификатор установки.
- Группируйте ошибки по `error.type` и хешу `error.message`.
- Храните исходные stack trace ограниченное время; для аналитики предпочитайте агрегированные данные.
- Ограничивайте размер тела запроса и возвращайте `413` для слишком больших пакетов.

---

## ⚙️ Настройки клиента (`config.json`)

```json
"telemetry": {
    "enabled": true,
    "endpoint": "https://bespredel.name/api/cvcounter/telemetry",
    "send_errors": true,
    "send_usage": true,
    "flush_interval_sec": 3600,
    "max_batch_size": 200,
    "max_queue_size": 400,
    "max_stack_chars": 8000,
    "error_dedup_sec": 600,
    "timeout_sec": 10,
    "hmac_secret": "",
    "compress": true
}
```

`install_id` хранится отдельно от конфигурации: `storage/telemetry/install_id`.

Числовые параметры ограничиваются допустимыми диапазонами. Если значение в `config.json` выходит за границы, валидатор настроек сообщает об этом и использует значение по умолчанию:

| Параметр | Допустимый диапазон | Значение по умолчанию |
|---|---:|---:|
| `flush_interval_sec` | 1–86400 | 3600 |
| `max_batch_size` | 1–500 | 200 |
| `max_queue_size` | 1–5000 | 400 |
| `max_stack_chars` | 1–100000 | 8000 |
| `error_dedup_sec` | 1–86400 | 600 |
| `timeout_sec` | 1–60 | 10 |

Параметр `max_queue_size` применяется при запуске worker. После его изменения требуется перезапустить приложение; если работающий worker продолжает использовать прежнее значение, это отражается в журнале.

---

## 📖 Связанные документы

- [REST API v1](api_ru.md)
- [Главная страница документации](README_ru.md)
- [Репозиторий CVCounter](https://github.com/BespredeL/CVCounter)
