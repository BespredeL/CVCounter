# CVCounter Documentation

[🇬🇧 English version](README.md) · [🇷🇺 Русская версия](README_ru.md)

Welcome to the CVCounter documentation. This page is the central entry point: choose what you want to do and jump directly to the relevant guide, reference, or API.

---

## Start here

| I want to… | Read |
|---|---|
| Understand the system, its features, and overall architecture | [Complete documentation — Wiki](wiki.md) |
| Install, configure, and run CVCounter | [Wiki: Installation & Deployment](wiki.md#-installation--deployment) |
| Understand application settings and configuration | [Wiki: Configuration Guide](wiki.md#-complete-configuration-guide-configjson) |
| Learn the web interface and operating modes | [Wiki: Web Interface](wiki.md#-web-interface--operation-modes) |
| Find answers to common questions | [Wiki: FAQ](wiki.md#-frequently-asked-questions-faq) |

New to the project? Start with the Wiki. The guides below focus on individual subsystems and developer workflows.

## Developer documentation

### Machine Learning Platform

For developers working with computer vision models, preparing custom datasets, or integrating new model architectures.

| I want to… | Read |
|---|---|
| Explore the ML Platform and choose a guide | [ML Platform documentation](ml-platform/README.md) |
| Understand how Detection Engine, Training Engine, and Dataset Engine work together | [Multi-Architecture Platform Overview](multi_architecture_guide.md) |
| Follow the complete workflow from my own video to a trained model deployed to a camera | [Practical Training: From Video to Inference](ml-platform/practical-training.md) |
| Implement a custom inference adapter or training provider | [Custom Architecture Integration](ml-platform/custom-architecture.md) |
| Select an architecture, load a model, and understand detection results | [Detection Engine](ml-platform/detection.md) |
| Train, fine-tune, or export a model | [Training Engine](ml-platform/training.md) |
| Create, validate, split, and convert a dataset | [Dataset Engine](ml-platform/datasets.md) |

> **Important:** inference adapters and training providers use different integration mechanisms. A custom detector can currently be registered through register_detector(). Training providers are loaded from a static core registry. The architecture integration guide documents this limitation and the required steps.

### Extensions

For developers who want to extend CVCounter without coupling custom functionality to the core counting pipeline.

| I want to… | Read |
|---|---|
| Get started with extension development | [Extension Development Guide](extensions.md) |
| Browse Extension API contracts and references | [Extensions Documentation Index](extensions/README.md) |
| Explore complete examples, from a minimal worker to an extension with its own UI | [Extension Examples](extensions/examples.md) |
| Define an extension using manifest.json | [Extension Manifest](extensions/manifest.md) |
| Understand workers, lifecycle, and FrameBroker | [Runtime and Lifecycle](extensions/runtime.md) |
| Add extension settings | [Extension Settings](extensions/settings.md) |
| Integrate a custom extension UI | [Extension UI](extensions/ui.md) |

### APIs and integrations

| I want to… | Read |
|---|---|
| Control CVCounter from external applications | [REST API v1](api.md) · [RU](api_ru.md) |
| Understand diagnostic events and telemetry delivery | [Telemetry API](telemetry_api.md) · [RU](telemetry_api_ru.md) |

## Reference library

| Document | What it covers |
|---|---|
| [Wiki (EN)](wiki.md) | Full system documentation: architecture, installation, configuration, UI, datasets, API, extensions, and FAQ. |
| [Wiki (RU)](wiki_ru.md) | Russian version of the complete system documentation. |
| [REST API v1](api.md) · [RU](api_ru.md) | Endpoints, authentication, roles, and request/response formats. |
| [Telemetry API](telemetry_api.md) · [RU](telemetry_api_ru.md) | Diagnostic payload schema, headers, and delivery behavior. |

## Directory layout

    docs/
    ├── README.md / README_ru.md       # Documentation home
    ├── wiki.md / wiki_ru.md           # Complete Wiki
    ├── api.md / api_ru.md             # REST API v1 (EN / RU)
    ├── telemetry_api.md / telemetry_api_ru.md # Telemetry API (EN / RU)
    ├── extensions.md / extensions_ru.md
    ├── extensions/                    # Extension guides and examples
    ├── multi_architecture_guide.md
    ├── multi_architecture_guide_ru.md
    └── ml-platform/                    # ML Platform index and Detection, Training, Dataset guides

## Project links

- [CVCounter repository](https://github.com/BespredeL/CVCounter)
- [Project website](https://cvcounter.createdby.ru)
- [Russian documentation](README_ru.md)

---

Not sure where to start? Read the [Wiki](wiki.md) for a broad introduction, or pick a task from the tables above.
