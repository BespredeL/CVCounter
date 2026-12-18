# Расширения CVCounter: разработка и эксплуатация

Руководство описывает текущую версию Extension API (версия 1): обнаружение, жизненный цикл, Python-worker, кадры с камер,
настройки, события, frontend-ресурсы, шаблоны и REST API.

## Общие сведения и жизненный цикл

Расширение — необязательный компонент CVCounter. Оно может добавлять Python-обработку, получать кадры с уже подключённых
камер, отправлять события, объявлять глобальные настройки и настройки камер, добавлять поля формы счётчика, а также
поставлять CSS, JavaScript, переводы и Jinja-шаблоны.

Ядро управляет подключениями к камерам и конвейером подсчёта. Расширение должно получать кадры через брокер CVCounter, а не
открывать второе RTSP/HTTP-подключение к той же камере. Python-расширения являются доверенным исполняемым кодом, а не
sandbox-плагинами. Режим process помогает изолировать сбои и блокирующие операции, но не ограничивает права ОС.

Жизненный цикл:

1. **Discovery** — чтение и проверка манифеста; Python-точка входа не импортируется.
2. **Enable** — сохранение extensions.<id>.enabled = true; worker не запускается.
3. **Start** — явный запуск включённого расширения.
4. **Runtime** — получение кадров и/или отправка событий.
5. **Stop** — запрос кооперативной остановки.
6. **Disable** — остановка worker и сохранение отключённого состояния. Настройки сохраняются.

Автоматического запуска расширений при старте приложения нет. Локальные расширения обнаруживаются по extensions/<id>
/manifest.json. Реестр также поддерживает установленные Python-дистрибутивы с entry point в группе cvcounter.extensions и
файлом cvcounter_extension.json; для разработки рекомендуется локальная структура в репозитории.

## Структура расширения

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

Для минимального worker обязательны только manifest.json и Python-точка входа. Имя каталога должно совпадать с ID в
манифесте. Необязательные зависимости храните в requirements.txt самого расширения, а не в зависимостях ядра.

## Манифест

Минимальный пример:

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

| Поле            | Назначение                                                                                                     |
|-----------------|----------------------------------------------------------------------------------------------------------------|
| id              | Стабильный ID: 2–64 строчных латинских буквы, цифры или подчёркивания; начинается с буквы.                     |
| name, version   | Обязательные название и строка версии.                                                                         |
| api_version     | Сейчас 1.                                                                                                      |
| entrypoint      | Вызываемая Python-точка входа: package.module:Factory.                                                         |
| capabilities    | Объявленные интеграции. Подписку на кадры включают frame_consumer, video_processor, detection или recognition. |
| execution       | thread, process или auto (по умолчанию auto; сейчас преобразуется в process).                                  |
| frame_delivery  | latest (по умолчанию) или all.                                                                                 |
| settings_schema | Описание настроек и полей счётчика.                                                                            |
| assets          | Явный список CSS/JS-файлов.                                                                                    |
| ui              | Описание HTML-компонентов.                                                                                     |
| routes          | Необязательный Flask Blueprint или фабрика (`package.module:bp`), монтируемая под `/extensions/<id>`.             |

Считайте id неизменяемым после публикации: он используется в конфигурации, событиях, переводах и пространствах имён
шаблонов. Неподдерживаемые capabilities являются описательными, пока для них не реализована интеграция ядра.

## Контракт Python-worker

Точка входа должна указывать на вызываемую фабрику без аргументов. Возвращённый объект обязан реализовать run(
stop_event, emit). Методы initialize(context), stop() и shutdown() необязательны.

    # extensions/example/extension.py
    class ExampleExtension:
        def initialize(self, context):
            self.context = context

        def run(self, stop_event, emit):
            emit({"type": "ready", "message": "Example extension is ready"})
            while not stop_event.wait(0.25):
                # Выполняйте небольшие порции работы и регулярно проверяйте stop_event.
                pass

        def stop(self):
            pass

        def shutdown(self):
            pass

emit принимает словари, которые можно сериализовать в JSON. Используйте type для идентификации события. Не отправляйте
NumPy-массивы, экземпляры моделей, файловые дескрипторы и другие несериализуемые значения.

ExtensionContext содержит:

- extension_id — ID из манифеста;
- config — глобальные настройки из extensions.<id>.settings с применёнными значениями по умолчанию;
- camera_settings — настройки камер после объединения значений по умолчанию и переопределений;
- frames — очередь кадров для расширений-потребителей, иначе None.

Не рассчитывайте получить во worker объекты Flask, сессии БД, контекст приложения или дескрипторы подключений к камерам.

## Режимы выполнения и остановка

| Режим   | Назначение                                                                                                  |
|---------|-------------------------------------------------------------------------------------------------------------|
| thread  | Управляемый daemon-поток для лёгких кооперативных задач.                                                    |
| process | Отдельный процесс через multiprocessing spawn; рекомендуется для CPU/GPU-инференса и блокирующих библиотек. |
| auto    | Сейчас преобразуется в process.                                                                             |

Runner импортирует точку входа, создаёт объект, при наличии вызывает initialize(context), отправляет событие жизненного
цикла running, затем вызывает run(stop_event, emit). При завершении вызываются необязательные stop() и shutdown().

Сначала выполняется кооперативная остановка. Если процесс не завершился за заданное время, он принудительно завершается.
Потоки Python нельзя безопасно уничтожить принудительно: расширения в режиме thread должны регулярно проверять событие
остановки и не выполнять неограниченно блокирующие операции.

## Получение кадров с камер

Объявите одну из capabilities, связанных с кадрами. Worker получает FramePacket через context.frames:

    import queue

    def run(self, stop_event, emit):
        while not stop_event.is_set():
            try:
                packet = self.context.frames.get(timeout=0.25)
            except queue.Empty:
                continue
            frame = packet.frame  # BGR NumPy-снимок; только для чтения.
            emit({
                "type": "frame_processed",
                "camera_id": packet.camera_id,
                "sequence": packet.sequence,
                "timestamp": packet.timestamp
            })

FramePacket содержит camera_id, возрастающий для камеры sequence, исходную временную метку timestamp, непрерывный
BGR-массив frame (только для чтения), frame_type (сейчас source) и небольшой metadata.

Политики:

- latest — очередь-буфер на один кадр; старые ожидающие кадры удаляются. Подходит для обработки живого видео.
- all — ограниченная очередь; новые кадры отбрасываются, когда она заполнена.

Настройки брокера находятся в extensions.<id>.frames:

| Ключ       | По умолчанию | Проверка                                                |
|------------|-------------:|---------------------------------------------------------|
| queue_size |            2 | Целое число 1–64; latest всегда использует один слот.   |
| max_fps    |          5.0 | Число 0–120; 0 означает отсутствие ограничения брокера. |
| cameras    |     не задан | Необязательный список ID камер.                         |

Если `frames.max_fps` не задан, брокер использует настройку расширения `process_fps`, а при её отсутствии — `5.0`. Чтобы отключить ограничение FPS брокера, явно задайте `frames.max_fps: 0`. Брокер не ждёт потребителя; копирование кадров и межпроцессная сериализация расходуют CPU и память.

## Схема настроек

Объявляйте settings_schema.tabs, settings_schema.fields и при необходимости settings_schema.counter_fields.
Поддерживаемые типы: text, textarea, number, integer, range, checkbox, select.

Области действия и хранение:

- extension: extensions.<id>.settings.<key>; глобальная вкладка настроек.
- camera: detections.<camera_id>.extensions.<id>.<key>; настройки конкретной камеры.
- camera_default: detection_default.extensions.<id>.<key>; настройки камеры по умолчанию, наследуемые до переопределения.

Для extension поле tab должно ссылаться на встроенную вкладку или вкладку, объявленную тем же расширением. Для остальных
областей tab должен быть равен camera или camera_default.

Пример:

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

Свойства поля: key, label, type, scope, tab, default, необязательный логический required, необязательные help и group,
непустой список строк options для select, числовые min, max, step для числовых типов. Сервер проверяет типы, варианты
select и числовые ограничения. Некорректная схема препятствует запуску расширения. Неизвестные ключи конфигурации и
настройки отключённых расширений сохраняются.

Во время работы context.config содержит глобальные настройки с применёнными значениями по умолчанию;
context.camera_settings[camera_id] содержит настройки камеры после объединения значений по умолчанию и индивидуальных
переопределений.

## Поля формы счётчика

Расширение может объявить поля, заполняемые соответствующим событием:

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

Когда worker отправляет событие с type plate_recognized, camera_id gate_1 и свойством plate, ядро передаёт
extension.plate_recognized счётчику этой камеры. source выбирает свойство payload. Ядро проверяет ID камеры и объявленное
событие. Это предварительное заполнение: оператор может изменить значение перед сохранением.

Необязательное свойство `template` (относительный путь к `.html` в каталоге `templates/` расширения) выводит собственный
элемент управления вместо стандартного текстового поля. Шаблон подключается из изолированного пространства
`extension_ui/<id>/` с обычным контекстом страницы, включая `field`. Небезопасные или отсутствующие шаблоны заменяются
стандартным полем ввода.

После успешных запросов Save, Reset или New batch страница счётчика отправляет на `document` DOM-события
`counter:saved`, `counter:reset` и `counter:new-batch`, чтобы скрипты расширений могли сбросить состояние полей.

## События

События worker, отправляемые через emit, должны быть JSON-совместимыми словарями. type становится окончанием имени
события ядра: plate_recognized преобразуется в extension.plate_recognized.

Внутренний EventBus хранит ограниченную историю (по умолчанию 1000 событий), ограничивает payload размером 65 536 байт
UTF-8 и увеличивает ID в течение жизни процесса приложения. История хранится в памяти и теряется при перезапуске; это не
постоянная доставка. Медленные подписчики могут терять события. Код ядра может отправлять события через
extension_manager.publish_event(name, payload, source_extension=...); имя должно быть непустой строкой длиной до 128 символов,
payload — JSON-объектом.

## Frontend-ресурсы и переводы

Объявляйте только те файлы, которые должны быть публичными:

    {
      "assets": {
        "css": ["assets/css/example.css"],
        "js": ["assets/js/example.js"]
      }
    }

Ядро отдаёт только перечисленные в манифесте файлы .css и .js из assets/. Ресурсы подключаются, пока расширение включено. Не
размещайте там секреты, приватную конфигурацию, исходники Python или веса моделей. Используйте пространства имён CSS/JS
и запускайте скрипты только при наличии собственных элементов расширения.

Рядом с манифестом можно разместить langs/en.json и/или langs/ru.json. Ключи переводов получают пространство имён
extension.<id>.<исходная строка> и объединяются с переводами выбранного языка.

## HTML-компоненты

Объявляйте Jinja-компоненты через ui.components:

    {
      "ui": {
        "components": [{
          "id": "status_panel",
          "template": "components/status_panel.html",
          "placement": "after_content"
        }]
      }
    }

Файл должен находиться в templates/components/status_panel.html. Поддерживаемые точки подключения:

- head — document head, после CSS расширения;
- body_start — после открывающего body;
- before_content — перед основным содержимым;
- after_content — после основного содержимого;
- body_end — в конце body, после скриптов ядра и расширений.

Шаблоны используют пространство имён extension_ui/<id>/<relative-path>, например
extension_ui/example/components/status_panel.html. ID компонентов должны быть уникальны внутри расширения. Пути должны быть
относительными .html-путями без .., пустых сегментов или обратных слешей. Компонент отображается, только если расширение
включено и файл существует в его templates/.

Шаблоны используют обычный контекст Jinja и автоматическое экранирование. Не применяйте safe к пользовательским данным
или событиям. Шаблоны — доверенный серверный код, а не sandbox. Пути загрузчика регистрируются при запуске: изменение
манифеста или шаблонов требует перезапуска приложения. Enable/Disable меняет видимость без пересоздания загрузчика.
Текущие слоты глобальные, из базового шаблона, а не отдельные для страниц камер, отчётов или счётчиков.

## Маршруты расширения

Расширение может объявлять собственные HTTP-маршруты через `"routes": "extensions.<id>.routes:bp"` (или функцию-фабрику, возвращающую `flask.Blueprint`) в `manifest.json`:

    # extensions/example/routes.py
    from flask import Blueprint, jsonify
    from system.auth import login_required

    bp = Blueprint("example", __name__)

    @bp.route("/status", methods=["GET"])
    @login_required
    def status():
        return jsonify({"ok": True})

Blueprint расширения монтируется при запуске приложения по префиксу `/extensions/<id>` (например, `/extensions/example/status`) с изолированным именем `extension_<id>`. Запросы к отключённому расширению автоматически возвращают `404`. Обработчики должны сами применять авторизацию (`@login_required` или `@api_key_required`) и не занимать путь `/extensions/<id>/assets/...`, зарезервированный для статических ресурсов. Изменения в `routes` требуют перезапуска приложения.

## Установка и эксплуатация

1. Поместите расширение в extensions/<id>/; имя каталога и ID в манифесте должны совпадать.
2. Установите зависимости в Python-окружение CVCounter: pip install -r extensions/<id>/requirements.txt.
3. Перезапустите CVCounter для обновления обнаружения и загрузчиков шаблонов.
4. Проверьте GET /api/v1/extensions, включите расширение и явно запустите его.

Эталонной реализацией служит встроенное расширение распознавания номеров (`extensions/license_plate/`). Его зависимости устанавливаются командой:
`pip install -r extensions/license_plate/requirements.txt`.
CPU-backend использует `fast-alpr[onnx]`; GPU требует совместимые ONNX Runtime GPU и `fast-alpr[onnx-gpu]`.

Enable сохраняет разрешение; Start запускает; Stop оставляет расширение включённым; Disable останавливает и сохраняет
отключённое состояние. Настройки сохраняются. Изменения Python-кода, зависимостей, манифеста или шаблонов требуют
перезапуска приложения. Изменения настроек работающего worker обычно требуют Stop/Start для пересоздания контекста.

## REST API

Все endpoints находятся под /api/v1 и требуют API-ключ. Для GET нужна роль read, для POST-операций управления — admin.

| Метод | Endpoint              | Роль  | Назначение                                            |
|-------|-----------------------|-------|-------------------------------------------------------|
| GET   | /extensions              | read  | Список обнаруженных расширений и состояний.              |
| GET   | /extensions/{id}         | read  | Метаданные, ошибка схемы настроек, статистика кадров. |
| GET   | /extensions/events       | read  | Последние события по курсору ID.                      |
| GET   | /extensions/frames/stats | read  | Статистика доставки и потерь кадров.                  |
| POST  | /extensions/{id}/enable  | admin | Сохранить включённое состояние.                       |
| POST  | /extensions/{id}/disable | admin | Остановить и сохранить отключённое состояние.         |
| POST  | /extensions/{id}/start   | admin | Запустить включённое расширение.                          |
| POST  | /extensions/{id}/stop    | admin | Остановить расширение.                                    |
| POST  | /extensions/{id}/restart | admin | Перезапустить включённое расширение.                      |

Примеры:

    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions/example/enable
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions/example/start
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions/example/stop
    curl -X POST -H "X-API-Key: YOUR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions/example/disable
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" "http://127.0.0.1:5000/api/v1/extensions/events?after_id=0&limit=100"
    curl -H "X-API-Key: YOUR_READ_OR_ADMIN_KEY" http://127.0.0.1:5000/api/v1/extensions/frames/stats

Для событий используются after_id (неотрицательное целое) и limit (1–500, по умолчанию 100). Stop/Restart принимают
необязательное JSON {"timeout":5}; время ожидания — от 0 до 60 секунд.

## Тестирование и устранение проблем

Перед публикацией проверьте манифест, импорт точки входа, зависимости, наличие ресурсов и шаблонов, настройки и переопределения камер, кооперативную остановку, отсутствие/повреждение кадров, ошибки инференса, медленного потребителя, сериализацию событий и поведение Disable.

| Симптом                | Что проверить                                                                             |
|------------------------|-------------------------------------------------------------------------------------------|
| Расширение не найдено      | JSON манифеста, совпадение каталога и ID, версию API, логи обнаружения, дублирующиеся ID. |
| Не включается          | Схему настроек и типы значений конфигурации.                                              |
| Включён, но остановлен | Запустите явно; проверьте состояние и события worker.                                     |
| Worker завершается     | Точку входа, импорты, зависимости, traceback.                                             |
| Нет кадров             | Frame-capability, состояние worker, активность камеры, allow-list и включение для камеры. |
| UI не отображается     | Включение расширения, декларацию, placement, путь, перезапуск приложения.                     |
| Нет ресурсов           | Allow-list манифеста, путь к файлу, включение расширения, кеш браузера.                       |

## Безопасность и производительность

Устанавливайте только доверенные расширения: Python-код выполняется с правами ОС приложения. Process не является sandbox.
Объявленные assets публичны. Проверяйте внешние данные и payload событий. События должны быть небольшими и
JSON-совместимыми; история ограничена и не является постоянным хранилищем. Считайте кадры доступными только для чтения,
не храните их бесконечно и не открывайте дополнительные потоки камеры. Потоки thread должны кооперативно
останавливаться. Ограничивайте очереди и частоту инференса, чтобы медленное расширение пропускало работу, а не задерживал
подсчёт. Используйте пространства имён CSS, JS, переводов, ID компонентов и путей шаблонов.
