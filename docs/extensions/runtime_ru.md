# Runtime API: worker, кадры и события

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Language](https://img.shields.io/badge/language-RU-blue.svg)](runtime.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇷🇺 Русская версия](runtime_ru.md) · [🇬🇧 English version](runtime.md)

## 🔄 Контракт worker

`entrypoint` создаёт объект, реализующий:

```python
run(stop_event, emit)
```

Дополнительно могут быть реализованы `initialize(context)`, `stop()` и `shutdown()`.

Рекомендуемый шаблон:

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

Не выполняйте бесконечные блокирующие операции без таймаута. Регулярно проверяйте `stop_event`.

## 📌 ExtensionContext

| Поле | Назначение |
|---|---|
| `extension_id` | Идентификатор расширения. |
| `config` | Глобальные настройки worker. |
| `camera_settings` | Настройки камер после объединения defaults и overrides. |
| `frames` | Очередь FramePacket или `None`. |
| `data_dir` | Зарезервировано контрактом, сейчас не заполняется менеджером. |
| `app_version` | Зарезервировано контрактом, сейчас не заполняется менеджером. |

Контекст сериализуется для передачи в процесс. Не добавляйте в него Flask-объекты, ORM-сессии, capture handles или другие локальные ресурсы процесса.

## 🎞️ FramePacket

| Поле | Описание |
|---|---|
| `camera_id` | ID камеры. |
| `sequence` | Номер доставленного кадра для камеры. |
| `timestamp` | Временная метка источника. |
| `frame` | NumPy BGR snapshot. |
| `frame_type` | Сейчас `source`. |
| `metadata` | Дополнительные небольшие данные. |

Считайте `frame` неизменяемым. Создавайте копию перед изменением и не удерживайте кадры дольше необходимого.

## 🎞️ Подписка на кадры

Добавьте одну из capabilities: `frame_consumer`, `video_processor`, `detection`, `recognition`.

Настройки подписки хранятся в `extensions.<id>.frames`:

| Ключ | Default | Допустимое значение |
|---|---:|---|
| `queue_size` | 2 | integer 1–64; для `latest` принудительно 1 |
| `max_fps` | 0 или process_fps | number 0–120; 0 отключает ограничение |
| `cameras` | null | список ID камер или отсутствие ограничения |

FrameBroker принимает ссылку на исходный кадр в цикле камеры, а копирование и отправку выполняет отдельный dispatcher thread. Это не блокирует цикл подсчёта операциями копирования и IPC.

### Важное поведение latest/all

Обе политики используют ограниченную очередь. `latest` задаёт вместимость 1. При заполненной очереди текущая реализация пропускает новый кадр и увеличивает счётчик dropped; она не вытесняет уже поставленный кадр. `all` также не является гарантированной доставкой каждого кадра: при переполнении новые кадры отбрасываются.

Если worker медленнее источника, ограничивайте `max_fps`, сокращайте время инференса или выбирайте очередь подходящего размера.

## 📡 События

Отправка:

```python
emit({
    "type": "object_detected",
    "camera_id": "camera_1",
    "confidence": 0.94,
    "field_values": {"label": "car"}
})
```

Worker передаёт `emit()` словарь события. Поле `type` используется как суффикс имени, а остальные ключи становятся `payload`. Например, `{"type":"object_detected","camera_id":"cam_1","count":3}` превращается в событие с `name: "extension.object_detected"` и `payload: {"camera_id":"cam_1","count":3}`. Если `type` отсутствует, используется `message`.

Внутренняя очередь IPC worker ограничена 256 сообщениями. `emit()` не блокируется: если очередь заполнена, сообщение отбрасывается без подтверждения отправителю. Поэтому события подходят для уведомлений и обновления UI, но не для гарантированного учёта критически важных данных.

Имя становится `extension.object_detected`. Payload должен быть JSON-сериализуемым. Не отправляйте NumPy arrays, изображения, модели, файловые дескрипторы или большие бинарные данные.

EventBus хранит ограниченную историю в памяти (по умолчанию 1000 событий), ограничивает payload 65 536 байт UTF-8. История не сохраняется при перезапуске; это не durable queue и не гарантия доставки.

## 🔄 Жизненный цикл

Состояния: `discovered`, `disabled`, `stopped`, `starting`, `running`, `stopping`, `failed`.

Остановка кооперативная. Для процесса после таймаута применяется terminate. Для потока принудительная безопасная остановка невозможна — worker должен сам завершаться.

Подробнее о REST lifecycle endpoints — в [основном руководстве](../extensions_ru.md#13-rest-api-управления).


---

## 📚 Дополнительная документация

- [Основное руководство](../extensions_ru.md)
- [Версия на другом языке](runtime.md)
- [CVCounter repository](https://github.com/BespredeL/CVCounter)
