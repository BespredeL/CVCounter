# CVCounter ML Platform

[![Website](https://img.shields.io/badge/website-cvcounter.createdby.ru-4dabf7.svg)](https://cvcounter.createdby.ru)
[![Author](https://img.shields.io/badge/author-bespredel.name-8a2be2.svg)](https://bespredel.name)
[![Documentation](https://img.shields.io/badge/documentation-ML--Platform-458a7b.svg)](README_ru.md)
[![Language](https://img.shields.io/badge/language-EN-blue.svg)](README_ru.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0-458a7b.svg)](../../LICENSE)

[🇬🇧 English version](README.md) · [🇷🇺 Русская версия](README_ru.md)

## 📚 Contents

CVCounter's ML Platform groups the subsystems responsible for preparing data, training models, and running inference. Each engine has its own responsibilities and integration contracts.

| Component | Responsibility | Documentation |
|---|---|---|
| **Detection Engine** | Load models and run inference using supported architectures and runtime backends. | [Detection Engine](detection.md) |
| **Training Engine** | Train and fine-tune models through available training providers, then export supported artifacts. | [Training Engine](training.md) |
| **Dataset Engine** | Create, validate, split, and convert datasets for supported workflows. | [Dataset Engine](datasets.md) |

## 🚀 Getting started

If you are new to the platform, start with the [Multi-Architecture Platform Overview](../multi_architecture_guide.md). It explains how the three engines fit together and includes quick-start examples for inference and training.

For a complete end-to-end workflow, follow [Practical Training: From Video to Inference](practical-training.md).

## 🧩 Extending the platform

Read [Custom Architecture Integration](custom-architecture.md) to understand how to implement an inference adapter or training provider, including the current registry limitations.

> **Important:** inference adapters and training providers use different integration mechanisms. A custom detector can currently be registered through `register_detector()`. Training providers are loaded from a static core registry.

## 📖 Guides

| Guide | What it covers |
|---|---|
| [Detection Engine](detection.md) | Model architectures, loading, inference backends, result contracts, and ONNX configuration. |
| [Training Engine](training.md) | Provider capabilities, input preparation, training, fine-tuning, and export. |
| [Dataset Engine](datasets.md) | Dataset structure, validation, sequence-aware splitting, and format conversion. |
| [Practical Training](practical-training.md) | A complete workflow from source video and annotation to training and camera inference. |
| [Custom Architecture Integration](custom-architecture.md) | Implementing and integrating custom inference adapters and training providers. |

---

[Multi-Architecture Platform Overview](../multi_architecture_guide.md) · [Documentation home](../README.md) · [CVCounter repository](https://github.com/BespredeL/CVCounter)
