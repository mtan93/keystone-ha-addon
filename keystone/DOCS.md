# Keystone

[Keystone](https://github.com/seeARMS/keystone) is a free, open-source virtual
**AI Key** and **AI Port** for UniFi Protect. UniFi Protect adopts it like
Ubiquiti's hardware and sends it the same work: plain-English *Find Anything*
search, event descriptions, and smart detections for third-party ONVIF cameras.
Open models do the work on your own network.

This add-on runs Keystone's all-in-one image, `ghcr.io/seearms/keystone-aio`.
The image includes the PostgreSQL search database that Protect uses for Find Anything.

> Keystone is an unofficial community project and is not affiliated with Ubiquiti.
> This add-on is a community wrapper and is not affiliated with Keystone's author.

## Before you start

- **UniFi Protect 7.3 or newer** on a UniFi console on the same network.
- **Ollama with a vision model** (optional, for event descriptions). Ollama can run
  on another computer, such as a PC with a GPU. For example, run `ollama pull qwen3.5:9b`.
  Search and smart detections work without it.
- **Memory:** about 4 GB of free RAM, or about 2 GB with *Search model precision* set
  to `int8`. On an 8 GB machine, use `int8`: Home Assistant and its other add-ons
  usually leave too little for `fp32`. Face recognition and license plates add about
  0.5 GB, and *gfpgan* face enhancement about 340 MB while it is working. The first
  start downloads about 1.6 GB of models.
- **A fixed IP address for Home Assistant.** Set a DHCP reservation for it.
  Protect remembers the address it adopted Keystone at.
- **Free ports on the Home Assistant host.** Protect expects all of Keystone's
  ports at a single address, so the add-on uses the host's network:

  | Port | Used for |
  | --- | --- |
  | TCP 8080 | AI Key adoption and management |
  | TCP 443 | AI Port adoption (free it by turning off the virtual AI Port) |
  | TCP 5432 | Find Anything search database (PostgreSQL over TLS) |
  | TCP 8088 | Keystone's status dashboard |
  | UDP 10001 | UniFi device discovery |

  These add-ons use some of the same ports and can't run alongside Keystone on
  the same host: **NGINX SSL proxy** (443), **PostgreSQL / TimescaleDB** (5432),
  and the **UniFi Network Application** (8080 and UDP 10001). If a port is taken,
  the log shows `address already in use`.

## Installation

1. Add this repository to Home Assistant: **Settings → Add-ons → Add-on Store →
   ⋮ → Repositories**. Newer versions call this section **Apps**.
2. Find **Keystone** in the store and select **Install**. Home Assistant builds the
   add-on on your machine, which takes a few minutes.
3. On the **Configuration** tab, set **UniFi Protect controller IP**. For event
   descriptions, also choose a **Description provider** (see
   [Event descriptions](#event-descriptions)).
4. Start the add-on and watch the **Log** tab. The first start spends several
   minutes downloading models.
5. In UniFi Protect, open **UniFi Devices** and adopt the discovered **AI Key** and
   **AI Port**. Then pair your third-party cameras with the AI Port.
   The factory login is `ubnt` / `ubnt`, and Protect replaces it during adoption.

## Configuration

| Option | What it does |
| --- | --- |
| UniFi Protect controller IP | Your Protect console's IP address. Required. Only this address may log in to the search database. |
| Description provider | Who writes event descriptions: `ollama` (the default), `openai`, `anthropic` or `off`. See [Event descriptions](#event-descriptions). |
| Server URL | Your Ollama server, for example `http://192.168.1.50:11434`; blank turns descriptions off. Leave it blank for OpenAI and Anthropic. |
| Vision model | The model that writes descriptions. For Ollama the default is `qwen3.5:9b`; use `qwen3.5:4b` on smaller machines. OpenAI and Anthropic default to `gpt-4.1-mini` and `claude-haiku-4-5`. |
| API key | Your OpenAI or Anthropic API key. Hidden on the Configuration tab and never written to the log. |
| Event time limit (seconds) | How long Keystone works on each event, description included. The default is Keystone's 120. Raise it, for example to 300, for a slow Ollama server. |
| Description timeout (seconds) | How long to wait for each event description. The default is 100. Keep it at least 10 seconds below the event time limit. |
| Frames per event | How many frames of each event go to Ollama, from 1 to 5. The default is 3. Use 1 on a slow server. |
| Frame size (pixels) | The longest side of each frame sent to Ollama. The default is 960. Use 640 on a slow server. |
| Keep model loaded for | How long Ollama keeps the vision model in memory after a description: `5m` (the default), `30m`, `1h`, `0` to unload it at once, or `-1m` to keep it loaded. |
| Virtual AI Port | On by default. Gives third-party ONVIF cameras Protect's smart detections. Uses port 443. The AI Key is always on. |
| Face recognition | On by default. Protect's face recognition for G4/G5 and AI Port cameras, and names from the faces folder. See [Face recognition](#face-recognition). |
| License plate recognition | On by default. Reads plates locally for Protect's Known Vehicles. See [License plates](#license-plates). |
| Face enhancement | `gfpgan` (the default) restores faces when Protect asks; `pillow` only sharpens and uses almost no RAM; `off` turns it off. See [Face enhancement](#face-enhancement). |
| Speech to text | Off by default. Transcribes speech in camera audio for Protect's event timeline. See [Speech to text](#speech-to-text). |
| Speech to text model | `whisper-base` (the default), `whisper-tiny`, `whisper-small`, or an English-only `.en` model. |
| Speech to text language | Optional. Blank detects each clip's language; a code such as `en` is more reliable for short clips. |
| Open dashboard to the network | Serves the status dashboard at `http://<home-assistant-ip>:8088`. The dashboard has no login, so it is off by default. |
| Search model precision | `fp32` (the default) is the most accurate. `int8` needs about half the RAM. |
| Intel GPU acceleration | On by default. Runs Keystone's models on the Intel iGPU and decodes AI Port video on it. See [Hardware acceleration](#hardware-acceleration). |
| Send events to Home Assistant's MQTT broker | Publishes each event description to the Mosquitto add-on, if it is installed. |
| Log level | How much Keystone writes to the log. |
| Advertised IP address | Optional. Set it only if Home Assistant has more than one network and Protect can't reach Keystone. |

### Event descriptions

Keystone can write a one-sentence description of each event, which Protect shows and
searches. Choose who writes it with **Description provider**:

- **`ollama`** (the default): your own Ollama server. Nothing leaves your network. It needs
  a fast machine: on a mini PC's CPU or integrated graphics, one event can take minutes.
  Set **Server URL** to the server's address; with it blank, descriptions are off.
- **`openai`**: OpenAI's API, `gpt-4.1-mini` by default. Answers in a few seconds. Set
  **API key** to a key from platform.openai.com, and add credit to the account. OpenAI plans
  to retire `gpt-4.1-mini` on 14 January 2027. Keystone works only with models that accept
  `max_tokens` and `temperature`, so not with OpenAI's reasoning models such as GPT-5.
- **`anthropic`**: Anthropic's API, `claude-haiku-4-5` by default. Set **API key** to a key
  from console.anthropic.com. `claude-haiku-5-5` costs less, but it thinks before answering,
  and Keystone's replies are short enough (220 tokens, 100 for summaries) that the thinking
  can use them up; it hasn't been tested with Keystone.
- **`off`**: no descriptions. Search, detections, faces and number plates still work.

With `openai` or `anthropic`, each event's frames are sent to that company. Rough costs per
1,000 events, at 1 frame of 640 px / 3 frames of 640 px / 3 frames of 960 px:
`gpt-4.1-mini` about $0.80 / $1.30 / $2, and `claude-haiku-4-5` about $2.20 / $3 / $4.50.
Your provider's usage page shows the real figures.

### Everything else: `config.yaml`

Keystone has many more settings, including recognition thresholds, speech-to-text,
and resource tuning. The first start writes them all to
`config.yaml` in the add-on's config folder:

```
/addon_configs/<id>_keystone/config.yaml
```

You can open that folder with the **Samba share** add-on (the `addon_configs`
share), **Studio Code Server**, or **SSH**. Restart the add-on after you edit the file.
Options on the Configuration tab override the matching settings in `config.yaml`.
**Frame size** is written into `config.yaml` (`vision.max_image_side`) at each start,
because Keystone only reads it from there.
Keystone's [README](https://github.com/seeARMS/keystone#readme) describes every setting.

### Face recognition

On by default. It gives Protect its own face recognition, so faces appear under
**Faces** and **Known Faces** in Protect, and you name people there:

- **G4/G5 cameras:** turn on *Legacy Camera Enhancement → Face Recognition* for the
  camera in Protect.
- **Cameras paired with the AI Port:** turn on *Face* detection for the camera.

To have Keystone also name people in its event descriptions, put 5–10 clear photos of
each person in their own folder, then restart the add-on:

```
/addon_configs/<id>_keystone/faces/<Person Name>/*.jpg
```

The face models (InsightFace) are downloaded on first start and are licensed for
non-commercial use only.

### License plates

On by default. Keystone reads plates locally and gives them to Protect, which files
them under **Known Vehicles**:

- **G4/G5 cameras:** turn on *Legacy Camera Enhancement → License Plate Recognition*.
- **Cameras paired with the AI Port:** turn on *License Plate* detection for the camera.

The models are about 25 MB.

### Face enhancement

Keystone answers Protect's **Enhance Face** requests. With `gfpgan` it restores the face
with GFPGAN, which takes about a second per face on the CPU. The 340 MB model downloads
the first time Protect asks, and unloads after 5 idle minutes. If it can't load, Keystone
uses `pillow` instead, which only upscales and sharpens. On a machine short of memory,
choose `pillow`.

### Speech to text

Off by default. Turn on **Speech to text** and restart the add-on, and Keystone tells
Protect it can transcribe speech. Protect then sends it the audio of events from cameras
with a microphone, and shows what was said in the event's timeline. Cameras without a
microphone get an empty transcript.

Keystone runs OpenAI's Whisper on the CPU. The model downloads the first time Protect asks
for a transcript and then stays loaded:

| Model | RAM | Notes |
| --- | --- | --- |
| `whisper-tiny` | least | Fastest, least accurate. |
| `whisper-base` | about 0.3 GB | The default. About 77 MB to download. |
| `whisper-small` | about 1 GB | More accurate, slower. |
| `whisper-base.en`, `whisper-small.en`, `distil-whisper-small.en` | as above | English only, and more accurate at it. |

To send the audio to a transcription server on another machine instead, such as
faster-whisper or whisper.cpp, set `stt.backend: openai` and `stt.base_url` in
`config.yaml`; the **Speech to text model** option is then not used.

## Using events in Home Assistant

With **Send events to Home Assistant's MQTT broker** on, Keystone publishes a JSON
message to `keystone/events/<camera id>` for every event it describes. The message
includes `description`, `tags`, `people`, and `cameraId`. For example, this
automation sends each description as a notification:

```yaml
alias: Camera event descriptions
triggers:
  - trigger: mqtt
    topic: keystone/events/#
actions:
  - action: notify.notify
    data:
      title: Camera event
      message: "{{ trigger.payload_json.description }}"
```

## Backups

Backups stop the add-on for a moment so the search database is saved consistently.
Downloaded models are left out of backups. Keystone downloads them again after a restore.

## Hardware acceleration

On Intel and AMD (x86-64) systems, the add-on includes Intel OpenVINO and the Intel GPU
drivers, so Keystone can use the iGPU:

- **Search, detection, faces and plates** run on the iGPU with OpenVINO.
- **AI Port camera video** is decoded on the iGPU with VA-API.

The drivers cover Intel iGPUs from 5th-gen Core (Broadwell) on, including Celeron and
Pentium J and N chips. 5th–10th gen chips use Intel's legacy driver, which the add-on
also installs.

Keystone tries the GPU first and falls back to the CPU by itself. Without a usable iGPU,
the models run on the CPU, as they would with the option off. The log shows which it
uses. For example, `Hardware acceleration on: OpenVINO and VA-API video decoding on
/dev/dri/renderD128` means the add-on found the GPU, and any `OpenVINO session init failed`
warnings after that mean a model fell back to the CPU. Keystone's dashboard also shows
the accelerator in use.

The first start on the GPU takes longer while OpenVINO compiles the models; it keeps the
results for later starts. If the GPU stops responding, Keystone exits so it can restart
with a fresh GPU connection. Turn on **Watchdog** on the add-on's Info tab so Home
Assistant restarts it. After 3 GPU failures in 30 minutes, Keystone stays on the CPU.

Turn off **Intel GPU acceleration** to run everything on the CPU. The add-on uses
OpenVINO's `GPU` device rather than Keystone's default, `AUTO:GPU,CPU`, which also
prepares every model on the CPU at startup and so needs more memory. To choose another
device, set `openvino_device` under `acceleration:` in `config.yaml`; the add-on keeps
any value other than Keystone's default. Other settings are there too.

Google Coral accelerators are not supported. Event descriptions run on your Ollama server,
so they use that machine's GPU.

## Troubleshooting

- **Protect doesn't find the AI Key:** check that Home Assistant and the Protect
  console are on the same network, and that nothing else uses port 8080 or UDP 10001.
- **The add-on stops right after starting:** read the log. The usual causes are
  a port that's already in use or a missing controller IP.
- **The log shows `Killed` and `status 137`, and the add-on keeps restarting:** Keystone
  ran out of memory while loading its models. Set *Search model precision* to `int8`.
  If it still happens, turn off **Intel GPU acceleration**. The host log
  (Settings → System → Logs → Host) shows an `Out of memory` line for each kill.
- **No event descriptions:** read the `Event descriptions` line in the log. For Ollama, check
  that the server URL is reachable from Home Assistant and that the vision model is installed
  in Ollama. For OpenAI and Anthropic, check the API key and that the account has credit.
- **Events fail with `TimeoutError`:** the event ran past its time limit (120 seconds unless
  you change **Event time limit**), and the description has to arrive within it. When that
  happens the whole event fails, so Protect gets no faces, plates or search data for it either.
  For a slow Ollama server, raise **Event time limit** (for example to 300) and set **Description
  timeout** 10–20 seconds lower. Fewer, smaller frames (**Frames per event** 1, **Frame size**
  640) or a smaller model also help. Events queue behind one another while Ollama works, and
  each one's time counts from when Protect sent it. If Ollama still can't keep up, use a
  cloud **Description provider**, or set it to `off`; everything else keeps working.
- **Keystone is killed (`status 137`) while Ollama runs on the same machine:** the two
  don't fit in the memory together. Run Ollama on another machine, or stop it.
- **An event fails with `ContentLengthError` or `HTTP 503` from `video/export`:** Protect
  stopped sending the event's clip part-way, then refused Keystone's retries. Protect sends
  the same event again each time the add-on reconnects, so it can fail after every restart.
  The add-on then uses the part of the clip that arrived, and the log says
  `Protect cut the clip short … using the part that arrived`. If the log says the part
  `can't be read` instead, or less than half arrived, the event fails. Play back that
  camera's recording around the event in Protect: a jump or freeze there is a gap in the
  recording. Cameras on the AI Port record through the add-on, so restarting it leaves a
  short gap in their recordings.
