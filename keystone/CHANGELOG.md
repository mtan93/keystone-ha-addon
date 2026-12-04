# Changelog

## 0.1.1.7

- When Protect stops sending an event's clip part-way and then refuses the retries
  (`ContentLengthError`, then `HTTP 503`), Keystone now uses the part of the clip that arrived,
  if at least half did. Before, the whole event failed, and failed again each time Protect
  re-sent it, which it does whenever the add-on reconnects.

## 0.1.1.6

- New options: **Description provider** (`ollama`, `openai`, `anthropic` or `off`) and
  **API key**, which is hidden on the Configuration tab and never logged. OpenAI and
  Anthropic use their own API addresses, and an Ollama model name is replaced by the
  provider's default (`gpt-4.1-mini` or `claude-haiku-4-5`), so choosing the provider and
  entering the key is enough.
- *Ollama URL* is now **Server URL**, and *Ollama timeout* is **Description timeout**.
  `ollama` keeps any provider set in `config.yaml`, so existing setups keep working.

## 0.1.1.5

- New options: **Speech to text** (off by default), **Speech to text model**
  (`whisper-base` by default) and **Speech to text language**. Keystone transcribes speech
  in camera audio with Whisper on the CPU, so Protect shows what was said in the event
  timeline.
- With **Ollama URL** blank (and no server in `config.yaml`), event descriptions are now
  turned off. Before, Keystone kept sending each event to the example's placeholder
  address until the event's time ran out, so the event failed.
- New option: **Event time limit**. Keystone gives each live event a fixed 120 seconds,
  description included, and the whole event fails when it runs out. The add-on now patches
  Keystone so this can be raised, for example to 300 for a slow Ollama server.
- **Ollama timeout** now defaults to 100 seconds, below the 120-second event time limit.
  The log says when the timeout is longer than the event time limit allows. (0.1.1.4
  suggested 300, which had no effect while events were limited to 120 seconds.)

## 0.1.1.4

- New options for event descriptions: **Ollama timeout** (300 seconds by default, up from
  Keystone's 75), **Frames per event** (3), **Frame size** (960 pixels) and **Keep model
  loaded for** (`5m`, down from Keystone's `30m`). On a slow Ollama server, use 1 frame at
  640 pixels.
- These options override the same settings in `config.yaml`. Frame size is written into
  `config.yaml` (`vision.max_image_side`), changing only that line.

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
