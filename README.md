# CVCounter - Real-Time Object Detection & Counting System

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Readme EN](https://img.shields.io/badge/README-EN-blue.svg)](https://github.com/BespredeL/CVCounter/blob/master/README.md)
[![Readme RU](https://img.shields.io/badge/README-RU-blue.svg)](https://github.com/BespredeL/CVCounter/blob/master/README_RU.md)
[![GitHub license](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](https://github.com/BespredeL/CVCounter/blob/master/LICENSE)

🧠 An open-source, self-hosted computer vision platform for real-time object detection, tracking, and counting.

CVCounter transforms video streams into actionable data. It combines configurable counting zones, multiple detection
architectures, hardware-accelerated inference, custom model training, datasets, extensions, and a REST API in one
web-based platform.

Designed for production environments, CVCounter can run on a local server and be accessed through a browser — without
installing client software on operator workstations.

### 🔗 Quick Links

- 🌐 [Project Website](https://cvcounter.createdby.ru)
- 📚 [Documentation](docs/README.md)
- 💬 [Community Discussions](https://github.com/BespredeL/CVCounter/discussions)
- 🐛 [Report a Bug](https://github.com/BespredeL/CVCounter/issues)
- 💡 [Request a Feature](https://github.com/BespredeL/CVCounter/discussions/new)


### 📑 Table of Contents

- [Project Demo](#project-demo)
- [Features](#features)
- [Use Cases](#use-cases)
- [How It Works](#how-it-works)
- [Installation](#installation)
- [Usage & Operating Modes](#usage-operating-modes)
- [Datasets & Training](#datasets-training)
- [Extensions](#extensions)
- [Supported Architectures & Inference Backends](#supported-architectures-inference-backends)
- [Configuration](#configuration)
- [Screenshots](#screenshots)
- [Author](#author)
- [Useful Links](#useful-links)
- [License](#license)
- [Support](#support)

---

<a id="project-demo"></a>

## 🎬 Project Demo

Take a look at CVCounter in action and explore its main features in this video.

**The video is currently without voice-over. I'll try to add narration in future videos. 😁**

[![CVCounter — Project Overview](https://img.youtube.com/vi/vKN0A2WoQ1Y/maxresdefault.jpg)](https://youtu.be/vKN0A2WoQ1Y)

*Click on the image to watch the video on YouTube.*

---

<a id="features"></a>

## ✨ Features

- 🎯 **Detection & Tracking:** Robust object tracking and real-time counting across single or multiple customizable
  polygon zones with motion direction filtering (8 vectors).
- 🎥 **Video Sources:** Support for RTSP network streams, USB/webcams, and local video files, with automatic event-driven
  video recording.
- 🏷️ **Classification:** Object counting broken down by classes with flexible class filtering.
- 📚 **Dataset Management:** In-browser frame capture (from stream, ZIP upload, recordings), bounding box/polygon
  annotation, YOLO + COCO export, training through pluggable training providers (Ultralytics YOLO, torchvision), and
  one-click deployment of trained weights.
- 🧠 **Multi-Architecture Object Detection Platform:** Pluggable Detection Engine supporting **Ultralytics YOLO**, **Roboflow RF-DETR**, **Peterande D-FINE**, and **OpenMMLab RTMDet**, alongside generic ONNX Runtime. Read more: [`docs/multi_architecture_guide.md`](docs/multi_architecture_guide.md).
- ⚡ **Multi-Backend Inference:** PyTorch CUDA, PyTorch CPU, ONNX Runtime (CPU/CUDA), and NVIDIA TensorRT FP16
  acceleration.
- 🏋️ **Training Engine & Fine-tuning:** Independent background training subsystem with checkpoint management (
  `best.pth`, `last.pth`), progress tracking, validation, and ONNX export.
- 📁 **Dataset Engine:** Dataset validation (YOLO TXT & COCO JSON), boundary checks, sequence data leakage prevention,
  and lossless two-way conversion.
- 📊 **Reports & Analytics:** Batch and shift history, class breakdowns, saved media viewer, and export/printing in A4
  format.
- 🚀 **1-Click Automated Setup:** Installer automatically detects GPUs (NVIDIA CUDA, AMD DirectML, Intel OpenVINO) and
  configures the environment.
- 🛠️ **Runtime Management:** Hardware acceleration diagnostics and one-click installation of missing inference libraries
  directly from the UI.
- 🧩 **Extensions:** Optional trusted Python workers that consume frames from the existing camera pipeline, emit events,
  add settings and counter-form fields, and ship their own UI. Enabled extensions start with the application. The
  bundled license-plate extension is the reference implementation. Read more: [
  `docs/extensions/README.md`](docs/extensions/README.md).
- 🔌 **REST API v1:** Full programmatic interface for integrations with CRM, ERP, Telegram bots, and external systems (
  API key authentication, access roles, counter controls, report queries, camera snapshots, and extension lifecycle).
  Read more: [`docs/api.md`](docs/api.md).
- 🔐 **Web Interface:** User authentication, visual zone editor, dynamic batch form fields, event logs, extension
  settings, and real-time system diagnostics.

> [!TIP]
> **Anonymous Telemetry:**  
> The application includes anonymous error and stability diagnostics to help improve the project (enabled by default;
> can be disabled anytime in settings: `telemetry.enabled: false`).  
> Video frames, camera URLs, and passwords are **never sent**.  
> Read more: [`docs/telemetry_api.md`](docs/telemetry_api.md).

---

<a id="use-cases"></a>

## 🚀 Use Cases

- 🏭 **Manufacturing & Logistics:** Counting products on conveyor belts, monitoring crates and pallets.
- 🏬 **Retail & Malls:** Customer counting, queue monitoring, and foot-traffic analytics.
- 🚗 **Traffic & Parking:** Vehicle counting, flow analysis, and license-plate recognition through an extension.
- 🛡️ **Security & Surveillance:** Perimeter crossing and restricted area monitoring.

---

<a id="how-it-works"></a>

## 🧠 How It Works

```mermaid
flowchart LR
    A[Video Stream<br>RTSP / Camera / File] --> B[Object Detection<br>YOLO / ONNX / DETR]
    B --> C[Tracker<br>Assign Track ID]
    C --> D{Zone<br>Intersection?}
    D -- Yes --> E[Record Count<br>Classes / Batches]
    E --> F[Web UI,<br>Reports & Media Storage]
```

1. **Video Ingestion:** Continuous frame reading from an IP camera, webcam, or video file.
2. **Inference:** Object detection using the configured model and backend.
3. **Tracking:** Persistent ID assignment across frames to prevent double-counting.
4. **Zone Monitoring:** Triggering counts when an object enters any defined polygonal zone.
5. **Reporting & Persistence:** Live counter updates, per-class breakdown, and database persistence.
6. **Extensions:** Enabled extensions receive copies of those frames, run their own worker, and can fill counter fields
   from events (for example a recognized plate). Counting does not wait on the extension.

---

<a id="installation"></a>

## 📦 Installation

### Method 1: Automatic 1-Click Installation (Recommended)

The installer automatically identifies your hardware acceleration profile (NVIDIA CUDA, AMD DirectML, Intel OpenVINO, or
CPU), creates a virtual environment, installs the required packages, and prepares the configuration:

- **Windows:**  
  Double-click **`install.bat`**.  
  To launch the app, double-click **`start.bat`**.

- **Linux / macOS:**
  ```bash
  chmod +x install.sh start.sh
  ./install.sh
  ./start.sh
  ```

> **Installer CLI options (`install.py`):**
> - `--profile [nvidia_cuda|amd_directml|intel_openvino|cpu]` — Manually force hardware profile
> - `--with-inference` — additionally install ONNX Runtime for the selected profile (CUDA/DirectML/OpenVINO)
> - `--with-pytorch` — additionally install PyTorch for ML providers that require it
> - `--with-ultralytics` — additionally install PyTorch and Ultralytics for `.pt` models and training
> - `--provider <name>` — select a built-in provider; repeat for multiple providers: `onnxruntime`, `openvino`,
    `pytorch`, `ultralytics`
> - `--with-extensions` — also install optional extension dependencies without a prompt
> - `--reinstall` — Force reinstallation of packages
> - `--no-color` — Disable colored console output

By default, the installer installs Core only, without PyTorch, Ultralytics, or ONNX Runtime.
Use `--with-inference` for high-performance ONNX Runtime inference.
Use `--with-ultralytics` for `.pt` models, auto-annotation, and YOLO training.
Individual runtime providers can also be selected with commands such as
`python install.py --provider onnxruntime` or
`python install.py --provider onnxruntime --provider ultralytics`.
OpenCV is included in Core and used for video ingestion and image processing.

---

### Method 2: Manual Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/BespredeL/CVCounter.git
   cd CVCounter
   ```

2. **Create and activate a virtual environment:**
    - **Windows:**
      ```bash
      python -m venv venv
      .\venv\Scripts\activate
      ```
    - **Linux / macOS:**
      ```bash
      python3 -m venv venv
      source venv/bin/activate
      ```

3. **Install core dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
   *(Optional)* For ONNX Runtime CPU inference:
   ```bash
   pip install -r requirements-onnxruntime.txt
   ```
   *(Optional)* For PyTorch `.pt` models and YOLO training:
   ```bash
   pip install -r requirements-ultralytics.txt
   ```
   *(Optional)* For Intel OpenVINO acceleration:
   ```bash
   pip install -r requirements-openvino.txt
   ```
   *(Optional)* For ONNX export/optimization:
   ```bash
   pip install -r requirements-onnx-export.txt
   ```

   **One-click alternative:** all optional packs — including PyTorch (CUDA/CPU build matched to your GPU),
   ONNX Runtime (CPU and CUDA), ONNX export tools, TensorRT, OpenVINO, Ultralytics, RF-DETR, D-FINE and RTMDet —
   can be installed from the web interface. Open **System Information** (`/system_info`) and press **Install**
   on the card of the runtime you need in the *AI Runtimes & Hardware Acceleration* block: the installer runs pip
   in the background, streams its log, can be cancelled, and asks to restart the server when it finishes.
   Administrator privileges are required when several users are configured.

4. **Prepare the configuration file:**
   ```bash
   cp config/config.example.json config/config.json
   ```

5. **Start the application:**
   ```bash
   python app.py
   ```
   Open your browser at `http://localhost:8080` (default login/password: `admin` / `admin`).

   > ⚠️ **Security**
   >
   > Change the default administrator password immediately after the first login.
   > Never expose the application to an untrusted network with default credentials.

---

### Method 3: Docker Compose

```bash
git clone https://github.com/BespredeL/CVCounter.git
cd CVCounter
docker-compose up --build
```

This command preserves the existing NVIDIA/CUDA deployment. To build and run the
Core image without PyTorch/Ultralytics, use the separate configuration:

```bash
docker compose -f docker-compose.core.yml up --build
```

---

<a id="usage-operating-modes"></a>

## 🖥️ Usage & Operating Modes

The web interface is optimized for operators on desktop screens and tablets:

1. **Primary Counter View (`/counter/<location>`)** — Live video stream with overlaid detection boxes, counting zones,
   real-time counters, defect/correction inputs, and batch controls.
2. **Text-Only View (`/counter/<location>/text`)** — Lightweight screen displaying only counters to conserve bandwidth
   and
   reduce client load.
3. **Multi-Camera Grid (`/counter_multi/text`)** — Unified summary view for monitoring all counters on a single screen.
4. **Datasets (`/datasets`)** — Frame capture, dataset annotation (boxes/polygons), and YOLO model training directly
   from your browser.
5. **Reports (`/reports`)** — Searchable count history, recorded event clips and snapshots, with A4 print and export
   options.
6. **System Information (`/system_info`)** — Runtime diagnostics, including the status of discovered extensions.

> [!TIP]
> **Operator Kiosk Mode:**  
> To prevent operators from closing the browser or navigating away:  
> `google-chrome --kiosk --start-fullscreen http://localhost:8080/counter/ExampleCam`

> **Performance Reference:**  
> On a modest setup (AMD Ryzen 5 3600, NVIDIA GTX 1050 Ti 4GB), the system smoothly handles 5–6 concurrent live video
> feeds with real-time detection.

---

<a id="datasets-training"></a>

## 📚 Datasets & Training

The built-in dataset suite lets you train custom vision models tailored to your specific objects:

1. Create a dataset and add images (via browser upload, ZIP file, or automatic capture from the camera feed).
2. Annotate images with bounding boxes or polygons.
3. Pick a training provider (Ultralytics YOLO or torchvision) and start training from the UI.
4. Apply the resulting weights to any counter with a single click.

Each dataset exports both as YOLO (`.txt` + `data.yaml`) and as framework-neutral COCO JSON
(`storage/datasets/<name>/coco/annotations/`), so you can fine-tune outside Ultralytics too.

You can also manage training via the CLI:

```bash
python train.py providers
python train.py train --config my-dataset --provider ultralytics --epochs 100 --export onnx
python train.py train --config my-dataset --provider torchvision --epochs 20
python train.py export --config my-dataset --export onnx
```

---

<a id="extensions"></a>

## 🧩 Extensions

Extensions are optional components that run beside the counting pipeline. The core keeps the camera connection. An
extension reads frame copies from an internal broker, emits JSON events, and can add settings, counter-form fields, CSS,
JavaScript, and its own HTTP routes under `/extensions/<id>`.

Enable an extension with `extensions.<id>.enabled: true` in `config/config.json` or from the settings UI. Turning it on
starts the worker immediately, and turning it off stops it. CVCounter also starts enabled extensions when the
application starts, and again when a counter starts. **System Information** (`/system_info`) shows status and lets an
administrator start, stop, or restart a worker after confirmation. The same actions are available through the REST API.

The repository includes a license-plate extension at `extensions/license_plate/`. Its packages stay out of the core
requirements file. The installer installs `extensions/license_plate/requirements.txt` when the extension is enabled in
config, or when the manifest marks those dependencies as required. `--with-extensions` installs every extension
dependency set. The same file can still be installed directly:

```bash
pip install -r extensions/license_plate/requirements.txt
```

The CPU backend uses `fast-alpr[onnx]`. GPU inference needs a compatible ONNX Runtime GPU build and
`fast-alpr[onnx-gpu]`.

Development and operations guide: [`docs/extensions.md`](docs/extensions.md).

---

<a id="supported-architectures-inference-backends"></a>

## 🧠 Supported Architectures & Inference Backends

Configure the `model_type` setting per counter (or leave as `"auto"` for automatic detection based on filename and
format):

| `model_type`              | Architecture / Backend Engine                                  | License    | Supported Model Formats           | Notes                                                                    |
|---------------------------|----------------------------------------------------------------|------------|-----------------------------------|--------------------------------------------------------------------------|
| **`auto`**                | Auto-detection                                                 | —          | `.onnx`, `.pt`, `.engine`, `.pth` | Recommended: automatically chooses architecture from filename and format |
| **`yolo`**, `ultralytics` | [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) | AGPL-3.0   | `.pt`, `.engine` (TensorRT)       | YOLOv8–YOLO26, native PyTorch, TensorRT engine, training, and tracking   |
| **`onnx`**, `onnxruntime` | [ONNX Runtime](https://onnxruntime.ai/)                        | MIT        | `.onnx` (YOLO, DETR, RTMDet)      | Fast, dynamic providers (CUDA, DirectML, OpenVINO, CPU)                  |
| **`rf_detr`**             | [Roboflow RF-DETR](https://github.com/roboflow/rf-detr)        | Apache-2.0 | `.pth`, `.pt`, `.onnx`            | Transformer-based RF-DETR detectors (Nano, Small, Medium, Large)         |
| **`d_fine`**              | [Peterande D-FINE](https://github.com/Peterande/D-FINE)        | Apache-2.0 | `.pth`, `.pt`, `.onnx`            | Real-time DETR with Fine-grained Distribution Refinement (N/S/M/L/X)     |
| **`rtmdet`**              | [OpenMMLab RTMDet](https://github.com/open-mmlab/mmdetection)  | Apache-2.0 | `.pth`, `.onnx`                   | High-speed OpenMMLab RTMDet detectors (Tiny, S, M, L, X)                 |

### Key Detection Parameters

| Parameter           | Applicable To    | Description                                                                                                 |
|---------------------|------------------|-------------------------------------------------------------------------------------------------------------|
| `weights_path`      | All              | Path to model file (`.onnx`, `.pt`, `.engine`, `.pth`)                                                      |
| `confidence`, `iou` | All              | Detection confidence threshold and NMS IoU threshold                                                        |
| `device`            | All              | Inference device (`0`, `"cpu"`, `"cuda"`, `"cuda:0"`)                                                       |
| `input_size`        | ONNX, DETR, YOLO | Model input size (`640` or `[640, 640]`)                                                                    |
| `vid_stride`        | All              | Frame stride (skip frames to reduce CPU/GPU load)                                                           |
| `classes`           | All              | Class filter and custom labels, e.g. `{"0": "Box"}`                                                         |
| `counting_areas`    | All              | List of polygon counting zones, BGR colors, and motion direction vectors                                    |
| `dataset_create`    | All              | Automatic frame capture (base path `storage/saved_images`, camera subfolder created automatically)          |
| `recording`         | All              | Event-driven video recording (base path `storage/saved_recordings`, camera subfolder created automatically) |

---

<a id="configuration"></a>

## ⚙️ Configuration

System settings are stored in `config/config.json`. On initial startup, it is automatically generated from
`config/config.example.json`.

Sample configuration structure:

```json5
{
    "general": {
        "debug": false,
        "default_language": "en",
        "log_path": "storage/logs/cvcounter.log"
    },
    "server": {
        "host": "0.0.0.0",
        "port": 8080
    },
    "db": {
        "uri": "sqlite:///config/database.sqlite"
    },
    "detection_default": {
        "model_type": "auto",
        "weights_path": "config/ultralytics/models/yolo11n.onnx",
        "confidence": 0.6,
        "iou": 0.7,
        "device": 0,
        "video_show_scale": 70,
        "video_show_quality": 50
    },
    "detections": {
        "Camera1": {
            "label": "Packaging Line #1",
            "video_path": "rtsp://admin:pass@192.168.1.50:554/stream1",
            "model_type": "auto",
            "weights_path": "config/ultralytics/models/yolo11n.onnx",
            "confidence": 0.65
        }
    }
}
```

> Full documentation of all settings (video recording, custom form fields, telemetry, zone setup) is available
> in [config/config.example.json](config/config.example.json) and in the [Wiki](docs/wiki.md).

---

<a id="screenshots"></a>

## 📸 Screenshots

<p align="center">
  <img src="docs/images/en/Index.png" alt="Home page" width="85%">
</p>

<p align="center">
  <img src="docs/images/en/CounterVideo.png" alt="Video counter with detection zone" width="85%">
</p>

<p align="center">
  <img src="docs/images/en/ReportsIndex.png" alt="Reports and analytics" width="85%">
</p>

<details>
<summary><b>View all screenshots (9 more)</b></summary>
<br>

| Description               | Screenshot                                                                  |
|---------------------------|-----------------------------------------------------------------------------|
| **Counting Zone Editor**  | <img src="docs/images/en/CounterArea.png" alt="Setting up a counting area"> |
| **Camera Settings Modal** | <img src="docs/images/en/CounterModalSetting.png" alt="Camera Setup">       |
| **Text-Only Mode**        | <img src="docs/images/en/CounterText.png" alt="Text Counter">               |
| **Multi-Counter Screen**  | <img src="docs/images/en/CounterMultiText.png" alt="Multi Counters">        |
| **Counter Reports List**  | <img src="docs/images/en/ReportsItems.png" alt="Counter Reports">           |
| **Detailed Report View**  | <img src="docs/images/en/ReportsItemShow.png" alt="View the report">        |
| **System Settings**       | <img src="docs/images/en/Settings.png" alt="Settings">                      |
| **System Information**    | <img src="docs/images/en/SystemInfo.png" alt="System Information">          |
| **Help & Docs**           | <img src="docs/images/en/Help.png" alt="Help page">                         |

</details>

---

<a id="author"></a>

## 👨‍💻 Author

**Aleksandr Kireev**

- Website: [bespredel.name](https://bespredel.name)
- Email: [hello@bespredel.name](mailto:hello@bespredel.name)
- GitHub: [@BespredeL](https://github.com/BespredeL)

---

<a id="useful-links"></a>

## 🔗 Useful Links

- **Documentation home:** [English](docs/README.md) | [Русский](docs/README_ru.md)
- Project Website: [https://cvcounter.createdby.ru](https://cvcounter.createdby.ru)
- Documentation (Wiki EN): [docs/wiki.md](docs/wiki.md)
- Extensions: [docs/extensions.md](docs/extensions.md)
- REST API v1: [docs/api.md](docs/api.md)
- Multi-Architecture Platform Guide: [docs/multi_architecture_guide.md](docs/multi_architecture_guide.md)
- Telemetry API Docs: [docs/telemetry_api.md](docs/telemetry_api.md)
- Inference
  Engines: [ONNX Runtime](https://onnxruntime.ai/) | [Ultralytics YOLO](https://github.com/ultralytics) | [Roboflow RF-DETR](https://github.com/roboflow/rf-detr) | [D-FINE](https://github.com/Peterande/D-FINE) | [OpenMMLab](https://github.com/open-mmlab/mmdetection)

---

<a id="license"></a>

## 📄 License

This project is licensed under the open-source **[GNU AGPLv3](LICENSE)** license.

---

<a id="support"></a>

## ⭐ Support

If you find this project useful, please support it by giving a **star ⭐** on GitHub!