# Changelog

## 0.1.1.1

- Intel iGPU acceleration, on by default: OpenVINO for Keystone's models and VA-API for
  AI Port video decoding, with Intel's GPU drivers for Broadwell and newer
  (including Intel's legacy driver for 6th–10th gen chips). Falls back to the CPU by itself.
- New option: **Intel GPU acceleration**.

## 0.1.1

- First version of the add-on, running Keystone 0.1.1 (`ghcr.io/seearms/keystone-aio:0.1.1`).
- The AI Key and the virtual AI Port are both on by default.
- Options for the Protect controller, Ollama, the virtual AI Port, the dashboard,
  search model precision, and Home Assistant's MQTT broker.
- `config.yaml` and the face gallery live in the add-on's config folder.
