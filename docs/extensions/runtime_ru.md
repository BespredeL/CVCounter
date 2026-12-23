# Runtime API: воркеры, кадры, события и Host API

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](runtime.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](runtime_ru.md) · [🇬🇧 English version](runtime.md)

## 🔄 Контракт воркера

`entrypoint` создаёт объект, реализующий:

```python
run(stop_event, emit)
```

Необязательные хуки: `initialize(context)`, `stop()` и `shutdown()`.

Рекомендуемый шаблон:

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

Избегайте бесконечных блокирующих операций. Регулярно проверяйте `stop_event`.

## 📌 ExtensionContext

| Поле | Назначение |
|---|---|
| `extension_id` | Идентификатор расширения. |
| `config` | Глобальные настройки воркера, вычисленные при запуске. |
| `camera_settings` | Настройки камер после объединения значений по умолчанию и переопределений. |
| `frames` | Очередь FramePacket или `None`. |
| `data_dir` | Абсолютный путь к каталогу данных расширения (`<data_root>/<id>`, по умолчанию `storage/extensions/<id>`). Создаётся до запуска воркера. |
| `app_version` | Строка версии приложения CVCounter. |
| `host` | Экземпляр `HostClient` для Extension Host API (или `None`, если канал host недоступен). |

Контекст сериализуется для процессного режима без `host`; воркер создаёт собственный клиент для IPC-каналов. Не помещайте в контекст Flask-объекты, ORM-сессии, захваты устройств и другие локальные для процесса ресурсы.

## 📡 Host API (`context.host`)

`context.host` — синхронный клиент запрос/ответ плюс очередь протолкнутых событий. Запросы воркера сериализуются, таймаут по умолчанию — 5 секунд. Неизвестный или отклонённый вызов выбрасывает `HostError`.

| Метод | Возможность | Назначение |
|---|---|---|
| `host.info()` | нет | Возвращает `extension_id`, `app_version`, `data_dir` и объявленные `capabilities`. |
| `host.get_config()` | нет | Возвращает `{"config": {...}, "camera_settings": {...}}` с последними сохранёнными значениями. |
| `host.request(method, params)` | зависит | Низкоуровневый вызов, используемый всеми помощниками; выбрасывает `HostError` при ошибке/неизвестном методе. |
| `host.storage_get(key)` | `storage` | Читает JSON-значение из хранилища расширения (`data_dir/kv/<key>.json`) или `None`. |
| `host.storage_set(key, value)` | `storage` | Атомарно сохраняет JSON-совместимое значение (до 256 КБ). |
| `host.storage_delete(key)` | `storage` | Удаляет сохранённое значение; возвращает `True`, если оно существовало. |
| `host.subscribe(*names)` | `events:subscribe` | Подписка на имена или шаблоны EventBus (до 64 шаблонов). Возвращает нормализованный список. |
| `host.unsubscribe()` | `events:subscribe` | Удаляет все подписки EventBus этого воркера. |
| `host.poll_events(limit=100)` | нет | Забирает уже протолкнутые события без блокировки. |
| `host.wait_event(timeout=0.5)` | нет | Ждёт одно протолкнутое событие; возвращает `None` по таймауту. |
| `host.log(level, message, **fields)` | нет | Неблокирующе отправляет запись в лог приложения. Уровни: `debug`, `info`, `warning`, `error`. |

Возможности — дисциплина и защита от ошибок для доверенного кода, а не песочница. Вызов метода без объявленной возможности завершается ошибкой вида `Capability 'storage' is required for host method 'storage.get'`.

Правила хранилища:

- Ключи должны соответствовать `^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`; выход за пределы каталога отклоняется.
- Значения должны быть JSON-сериализуемыми без `NaN`/`Infinity` и занимать не более 256 КБ.
- Хранилище привязано к ID расширения внутри его `data_dir`.

## 🎞️ FramePacket

| Поле | Описание |
|---|---|
| `camera_id` | ID камеры. |
| `sequence` | Номер доставленного кадра для камеры. |
| `timestamp` | Временная метка источника. |
| `frame` | NumPy BGR-снимок. |
| `frame_type` | Сейчас `source`. |
| `metadata` | Небольшие дополнительные данные. |

Считайте `frame` неизменяемым. Копируйте перед изменением и не удерживайте кадры дольше необходимого.

## 🎞️ Подписка на кадры

Объявите одну из возможностей: `frame_consumer`, `video_processor`, `detection`, `recognition`.

Параметры подписки находятся в `extensions.<id>.frames`:

| Ключ | По умолчанию | Допустимое значение |
|---|---:|---|
| `queue_size` | 2 | целое 1–64; для `latest` очередь получает по слоту на каждую подписанную камеру (без списка камер используется это значение) |
| `max_fps` | `process_fps` × активные камеры | число 0–120; 0 отключает лимит; явное значение — общий бюджет на все камеры |
| `cameras` | null | список ID камер или без ограничений |

FrameBroker принимает ссылку на исходный кадр в цикле камеры, затем копирует и отправляет его из отдельного потока-диспетчера. Это выносит копирование кадров и IPC из цикла подсчёта.

### Важное поведение latest/all

Обе политики используют ограниченные очереди. `latest` даёт каждой камере собственный слот и держит не больше одного непрочитанного кадра на камеру: пока предыдущий кадр камеры стоит в очереди, её новые кадры отбрасываются. При заполненной очереди входящий кадр пропускается и увеличивается счётчик потерь; уже стоящий в очереди кадр не вытесняется. `all` также не гарантирует доставку каждого кадра: при заполненной очереди входящие кадры теряются.

Если `max_fps` не задан, бюджет брокера равен `process_fps`, умноженному на число камер, которые питают подписку, поэтому каждая камера сохраняет свою частоту. Явно заданный `max_fps` — общий бюджет, поэтому при нескольких камерах делите его между ними.

Если воркер медленнее источника, ограничьте `max_fps`, уменьшите время инференса или выберите подходящий размер очереди.

## 📡 События и Host API

### Публикация событий

```python
emit({
    "type": "plate_recognized",
    "camera_id": "camera_1",
    "confidence": 0.94,
    "field_values": {"plate": "A123BC"}
})
```

Воркер передаёт словарь события в `emit()`. Значение `type` становится суффиксом имени события; остальные ключи — `payload`. Если `type` отсутствует, используется `message`.

События расширений именуются как `extension.<extension_id>.<type>`, например `extension.webhook_demo.status`.

Расширения могут объявить контракт событий в манифесте в `contributes.events` (`publishes` / `subscribes`). Объявление служит метаданными для обнаружения и проверки; подписки Host API по-прежнему запрашиваются во время работы через `host.subscribe(...)` и контролируются возможностью `events:subscribe`.

Очередь IPC-событий воркера ограничена 256 сообщениями. `emit()` неблокирующий; при заполненной очереди сообщение молча отбрасывается. События подходят для уведомлений и обновления UI, но не для гарантированного сохранения критичных бизнес-данных.

Payload должен быть JSON-сериализуемым. Не отправляйте массивы NumPy, изображения, модели, файловые дескрипторы и большие бинарные данные.

EventBus хранит ограниченную историю в памяти (по умолчанию 1 000 событий) и ограничивает payload 65 536 байтами UTF-8. История не сохраняется между перезапусками; это не надёжная очередь и не гарантия доставки.

### Подписка из воркера

С возможностью `events:subscribe`:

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

- Имена подписок могут быть точными или шаблонами с `*` (например, `counter.*`). В манифесте `subscribes` допускается завершающий шаблон `.*`; runtime-шаблоны подписки используют имена через точку.
- Подходящие события помещаются в ограниченную очередь воркера (256 событий). Проталкивание не гарантирует доставку: при переполнении события отбрасываются.
- Логи воркера через `host.log(...)` передаются в лог ядра и не публикуются как события EventBus.

### Каталог основных событий

Основные события — низкочастотные уведомления. Доставка кадров никогда не идёт через EventBus.

| Событие | Основные поля payload |
|---|---|
| `counter.saved` | `camera_id`, `location`, `correct_count`, `defect_count`, `custom_fields` |
| `counter.reset` | `camera_id`, `location` |
| `counter.reset_current` | `camera_id`, `location` |
| `camera.started` | `camera_id`, `location` |
| `camera.stopped` | `camera_id`, `location` |
| `settings.changed` | `scope` (`global` или `camera`), а для камеры — `camera_id`/`location` |

`settings.changed` никогда не содержит секретов; вызывайте `host.get_config()` для чтения свежих настроек.

## 🖥️ Серверные поля счётчика

Расширения могут объявлять поля счётчика с `persist: "event"`. Такие поля скрыты из формы оператора и заполняются на сервере по соответствующим событиям расширения. Точные правила объединения, TTL и расходования значений см. в [Настройках](settings_ru.md#counter_fields--поля-формы-счётчика).

## 🔄 Жизненный цикл

Состояния: `discovered`, `disabled`, `stopped`, `starting`, `running`, `stopping`, `failed`.

Остановка кооперативная. Процесс завершается принудительно по таймауту. Поток нельзя безопасно остановить принудительно, поэтому воркер должен завершиться сам. Остановка воркера очищает его подписки Host API и ожидающие серверные значения полей счётчика.

REST-методы жизненного цикла см. в [основном руководстве](../extensions_ru.md#13-lifecycle-rest-api).


---

## 📚 Дополнительная документация

- [Руководство разработчика](../extensions_ru.md)
- [Версия на другом языке](runtime.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
