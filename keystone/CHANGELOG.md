# Changelog

## 0.1.1.3

- Face recognition, license plate recognition and face enhancement are on by default,
  with new options for each: **Face recognition**, **License plate recognition** and
  **Face enhancement** (`gfpgan`, `pillow` or `off`). They feed Protect's own Faces,
  Known Vehicles and Enhance Face features.

## 0.1.1.2

- Uses less memory at startup with Intel GPU acceleration: the models go to OpenVINO's
  GPU device directly instead of `AUTO:GPU,CPU`, which also prepared each one on the CPU.
  A device you set in `config.yaml` is kept.
- On machines with less than 12 GB of RAM, the log suggests *Search model precision*
  `int8` while it is set to `fp32`.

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
