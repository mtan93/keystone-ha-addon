#!/usr/local/bin/python3 -I
"""Home Assistant add-on entrypoint for Keystone.

Turns the add-on options the Supervisor writes to /data/options.json into Keystone's
KEYSTONE_* environment variables, prepares /config (the add-on's config folder), then
hands off to the image's own entrypoint, which starts PostgreSQL and Keystone.
"""

from __future__ import annotations

import grp
import json
import os
import platform
import pwd
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

OPTIONS_FILE = Path("/data/options.json")
CONFIG_DIR = Path("/config")
CONFIG_FILE = CONFIG_DIR / "config.yaml"
EXAMPLE_CONFIG = Path("/app/config.example.yaml")
FACES_DIR = CONFIG_DIR / "faces"
UPSTREAM_ENTRYPOINT = "/app/docker/aio-entrypoint.sh"
PLACEHOLDER_OLLAMA = "192.0.2.20"
DRI_DIR = Path("/dev/dri")
MEMINFO = Path("/proc/meminfo")
# Keystone's shipped default, which the image copies into config.yaml on first start.
DEFAULT_OPENVINO_DEVICE = "AUTO:GPU,CPU"
# Description providers other than Ollama: name for the log, API address, default model.
CLOUD_PROVIDERS = {
    "openai": ("OpenAI", "https://api.openai.com/v1", "gpt-4.1-mini"),
    "anthropic": ("Anthropic", "https://api.anthropic.com/v1", "claude-haiku-4-5"),
}
LOW_MEMORY_GB = 12


def log(message: str) -> None:
    print(f"[keystone-addon] {message}", flush=True)


def load_options() -> dict:
    try:
        return json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log(f"{OPTIONS_FILE} not found; running with defaults.")
        return {}


def text(options: dict, key: str) -> str:
    value = options.get(key)
    return str(value).strip() if value is not None else ""


def flag(value: object) -> str:
    return "true" if value else "false"


def supervisor_mqtt() -> dict | None:
    """Return the MQTT broker Home Assistant provides (Mosquitto add-on), if any."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    request = urllib.request.Request(
        "http://supervisor/services/mqtt",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.load(response).get("data") or {}
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return data if data.get("host") else None


def reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def mqtt_host(service: dict) -> str:
    """Pick an address for the broker that works from the host network.

    The Supervisor names the broker by its container hostname (core-mosquitto), which a
    host-network add-on can't always resolve. Mosquitto publishes 1883 on the host by
    default, so fall back to the host's own addresses.
    """
    port = int(service.get("port") or 1883)
    candidates = [str(service["host"]), "127.0.0.1", "172.30.32.1"]
    for host in candidates:
        if reachable(host, port):
            return host
    # The broker may still be starting: keep its own name if it resolves here.
    try:
        socket.getaddrinfo(candidates[0], port)
    except OSError:
        return "127.0.0.1"
    return candidates[0]


def grant_gpu_access() -> list[str]:
    """Let the keystone user open the GPU device nodes Home Assistant passes in.

    The nodes keep the host's group ID (render or video), which usually has no name in
    the image. Give that ID a group and add keystone to it; the image's entrypoint starts
    Keystone with --init-groups, which picks the group up. Returns the render nodes.
    """
    render_nodes = []
    for node in sorted(DRI_DIR.glob("renderD*")) + sorted(DRI_DIR.glob("card*")):
        info = node.stat()
        if info.st_gid == 0:
            if info.st_mode & 0o006 != 0o006:
                log(f"{node} belongs to the root group, so Keystone can't open it.")
                continue
        else:
            try:
                group = grp.getgrgid(info.st_gid)
            except KeyError:
                subprocess.run(["groupadd", "--gid", str(info.st_gid), f"hostgpu{info.st_gid}"], check=True)
                group = grp.getgrgid(info.st_gid)
            if "keystone" not in group.gr_mem:
                subprocess.run(["usermod", "--append", "--groups", group.gr_name, "keystone"], check=True)
        if node.name.startswith("renderD"):
            render_nodes.append(str(node))
    return render_nodes


def total_memory_gb() -> float | None:
    try:
        for line in MEMINFO.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / (1024 * 1024)
    except (OSError, ValueError, IndexError):
        pass
    return None


def configured_setting(section: str, key: str) -> str | None:
    """Return section.key from config.yaml: "" if unset, None if the file is unreadable."""
    if not CONFIG_FILE.exists():
        return ""
    try:
        import yaml

        data = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        return None
    block = data.get(section) if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return ""
    return str(block.get(key) or "").strip()


def configured_openvino_device() -> str | None:
    """Return acceleration.openvino_device from config.yaml: "" if unset, None if unreadable."""
    return configured_setting("acceleration", "openvino_device")


def configure_vision_provider(options: dict, env: dict) -> tuple[str | None, str]:
    """Where event descriptions come from. Returns (summary for the log or None if off, provider).

    "ollama" (the default) leaves vision.provider in config.yaml as it is, so a provider set
    there keeps working. OpenAI and Anthropic get their own API address unless one is set,
    and a model name in Ollama's name:tag form becomes the provider's default model, so
    choosing the provider is enough. The API key reaches Keystone in its environment only
    and is never logged.
    """
    choice = text(options, "vision_provider").lower() or "ollama"
    if choice == "off":
        env["KEYSTONE_VISION_PROVIDER"] = "disabled"
        return None, "disabled"
    api_key = text(options, "vision_api_key")
    if api_key:
        env["KEYSTONE_VISION_API_KEY"] = api_key
    if choice in CLOUD_PROVIDERS:
        env["KEYSTONE_VISION_PROVIDER"] = choice
        provider = choice
    else:
        provider = (configured_setting("vision", "provider") or "ollama").lower()
    if provider == "disabled":
        return None, provider

    configured_url = configured_setting("vision", "base_url")
    url = env.get("KEYSTONE_VISION_BASE_URL") or configured_url or ""
    no_url = not url or PLACEHOLDER_OLLAMA in url
    model = env.get("KEYSTONE_VISION_MODEL") or configured_setting("vision", "model") or ""

    if provider == "ollama":
        # With no Ollama server anywhere, turn descriptions off rather than leave Keystone
        # sending each event to the example's placeholder address until its time runs out.
        if no_url and configured_url is not None:
            env["KEYSTONE_VISION_PROVIDER"] = "disabled"
            return None, "disabled"
        return f"Ollama {model} at {url}", provider

    if provider in CLOUD_PROVIDERS:
        name, api_url, default_model = CLOUD_PROVIDERS[provider]
        if no_url:
            url = env["KEYSTONE_VISION_BASE_URL"] = api_url
        elif ":11434" in url:
            log(f"'Server URL' {url} looks like an Ollama server. Leave it blank to use {name}'s API.")
        if ":" in model and not model.startswith("ft:"):
            log(f"'{model}' is an Ollama model name, so {name}'s {default_model} is used. "
                "Set 'Vision model' to choose another.")
            model = env["KEYSTONE_VISION_MODEL"] = default_model
        if not api_key and not configured_setting("vision", "api_key"):
            log(f"{name} needs an API key: set 'API key'. Event descriptions will fail until then.")
        return f"{name} {model} at {url}", provider

    return f"{provider} {model} at {url}", provider


def configure_speech_to_text(options: dict, env: dict) -> str:
    """Protect's event transcripts, from local Whisper. Returns a summary for the log.

    Keystone loads the model the first time Protect asks for a transcript, downloading it
    then. If config.yaml sends audio to a transcription server (stt.backend: openai), its
    model name is the server's, so the add-on's Whisper model is not applied.
    """
    enabled = bool(options.get("speech_to_text", False))
    env["KEYSTONE_STT_ENABLED"] = flag(enabled)
    language = text(options, "speech_to_text_language").lower()
    if language:
        env["KEYSTONE_STT_LANGUAGE"] = language
    if (configured_setting("stt", "backend") or "onnx").lower() == "onnx":
        engine = text(options, "speech_to_text_model") or "whisper-base"
        env["KEYSTONE_STT_MODEL"] = engine
    else:
        engine = "the transcription server in config.yaml"
    if not enabled:
        return "off"
    detected = language in ("", "auto")
    return f"on with {engine}, language {'detected automatically' if detected else language}"


def configure_acceleration(options: dict, env: dict) -> None:
    """Intel iGPU acceleration: OpenVINO for the models, VA-API for AI Port video decode.

    With a GPU, the models use OpenVINO's GPU device, and any model the GPU can't run falls
    back to the CPU. The GPU device is used directly instead of Keystone's default
    AUTO:GPU,CPU because AUTO also prepares each model on the CPU while the GPU compiles it,
    which needs memory a small machine doesn't have, and because Keystone recommends GPU
    with this OpenVINO version. A device set in config.yaml is left as it is. Without a GPU,
    the models go straight to the CPU: OpenVINO refuses AUTO:GPU,CPU when no GPU is present.
    """
    if not options.get("hardware_acceleration", True):
        env["KEYSTONE_ACCEL_PROVIDER"] = "cpu"
        env["KEYSTONE_ACCEL_FFMPEG_HWACCEL"] = "none"
        log("Hardware acceleration off: models and video decoding run on the CPU.")
        return
    if platform.machine() != "x86_64":
        env["KEYSTONE_ACCEL_PROVIDER"] = "cpu"
        log("Hardware acceleration needs an Intel or AMD (x86-64) system; using the CPU.")
        return
    render_nodes = grant_gpu_access()
    if render_nodes:
        env["KEYSTONE_ACCEL_PROVIDER"] = "auto"
        env["KEYSTONE_ACCEL_FFMPEG_HWACCEL"] = "auto"
        env["KEYSTONE_ACCEL_FFMPEG_DEVICE"] = render_nodes[0]
        if configured_openvino_device() in ("", DEFAULT_OPENVINO_DEVICE):
            env["KEYSTONE_ACCEL_OPENVINO_DEVICE"] = "GPU"
        log(f"Hardware acceleration on: OpenVINO and VA-API video decoding on {render_nodes[0]}.")
    else:
        env["KEYSTONE_ACCEL_PROVIDER"] = "cpu"
        log("Hardware acceleration on, but no usable GPU was found in /dev/dri; using the CPU.")


def number(options: dict, key: str, default: int) -> int:
    value = options.get(key)
    return int(value) if value not in (None, "") else default


def set_config_value(text: str, section: str, key: str, value: str) -> str:
    """Set section.key in YAML text, changing only that line so comments and layout stay."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(rf"{section}:\s*(#.*)?$", line)), None)
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return f"{text}{sep}{section}:\n  {key}: {value}\n"
    end = next(
        (i for i in range(start + 1, len(lines))
         if lines[i].strip() and not lines[i][0].isspace() and not lines[i].startswith("#")),
        len(lines),
    )
    pattern = re.compile(rf"^(\s+){key}:[ \t]*[^#\r\n]*?([ \t]+#[^\r\n]*)?(\r?\n)?$")
    for i in range(start + 1, end):
        match = pattern.match(lines[i])
        if match:
            lines[i] = f"{match.group(1)}{key}: {value}{match.group(2) or ''}{match.group(3) or ''}"
            return "".join(lines)
    indent = next(
        (m.group(1) for i in range(start + 1, end) if (m := re.match(r"^(\s+)[^\s#]", lines[i]))),
        "  ",
    )
    lines.insert(start + 1, f"{indent}{key}: {value}\n")
    return "".join(lines)


def write_config_overrides(max_image_side: int) -> None:
    """Put options that Keystone only reads from config.yaml into config.yaml.

    vision.max_image_side has no environment variable. The file is created from Keystone's
    example on first start (the image would otherwise do it a moment later), and only that
    line changes. If the result doesn't parse to the intended value, the file is left alone.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists() and EXAMPLE_CONFIG.exists():
        shutil.copyfile(EXAMPLE_CONFIG, CONFIG_FILE)
        log(f"Wrote {CONFIG_FILE} from Keystone's example; it holds every other setting.")
    if not CONFIG_FILE.exists():
        return
    old = CONFIG_FILE.read_text(encoding="utf-8")
    new = set_config_value(old, "vision", "max_image_side", str(max_image_side))
    if new == old:
        return
    try:
        import yaml

        ok = (yaml.safe_load(new) or {}).get("vision", {}).get("max_image_side") == max_image_side
    except Exception:
        ok = False
    if not ok:
        log(f"Couldn't set vision.max_image_side in {CONFIG_FILE}; check the file is valid YAML.")
        return
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    tmp.write_text(new, encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)


def prepare_config_dir() -> None:
    """Let the unprivileged keystone user read config.yaml and the face gallery.

    Files edited through Samba, SSH or Studio Code Server can come back owned by root
    with no group read, so permissions are put right on every start.
    """
    gid = grp.getgrnam("keystone").gr_gid
    uid = pwd.getpwnam("keystone").pw_uid
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG_DIR, os.stat(CONFIG_DIR).st_mode | 0o001)  # traverse only
    if CONFIG_FILE.exists():
        os.chown(CONFIG_FILE, 0, gid)
        os.chmod(CONFIG_FILE, 0o640)
    FACES_DIR.mkdir(mode=0o700, exist_ok=True)
    for root, _dirs, files in os.walk(FACES_DIR):
        os.chown(root, uid, gid, follow_symlinks=False)
        for name in files:
            os.chown(os.path.join(root, name), uid, gid, follow_symlinks=False)
    os.chmod(FACES_DIR, 0o700)


def main() -> None:
    options = load_options()
    env = os.environ.copy()

    controller = text(options, "controller_host")
    if not controller:
        log("Set 'UniFi Protect controller IP' on the add-on's Configuration tab, then start it again.")
        sys.exit(1)

    env["KEYSTONE_CONTROLLER_HOST"] = controller
    env["KEYSTONE_CONFIG"] = str(CONFIG_FILE)
    env["KEYSTONE_FACES_GALLERY_DIR"] = str(FACES_DIR)
    env["KEYSTONE_AIPORT_ENABLED"] = flag(options.get("aiport_enabled", True))
    env["KEYSTONE_FACES_ENABLED"] = flag(options.get("face_recognition", True))
    env["KEYSTONE_LPR_ENABLED"] = flag(options.get("license_plates", True))
    enhancement = text(options, "face_enhancement") or "gfpgan"
    env["KEYSTONE_ENHANCE_ENABLED"] = flag(enhancement != "off")
    if enhancement != "off":
        env["KEYSTONE_ENHANCE_BACKEND"] = enhancement
    env["KEYSTONE_WEB_BIND_HOST"] = "0.0.0.0" if options.get("dashboard_on_lan") else "127.0.0.1"
    speech_to_text = configure_speech_to_text(options, env)
    env["KEYSTONE_EMBEDDINGS_QUANTIZATION"] = text(options, "clip_precision") or "fp32"
    env["KEYSTONE_LOG_LEVEL"] = text(options, "log_level") or "INFO"

    for key, var in (
        ("vision_base_url", "KEYSTONE_VISION_BASE_URL"),
        ("vision_model", "KEYSTONE_VISION_MODEL"),
        ("advertise_ip", "KEYSTONE_DEVICE_ADVERTISE_IP"),
    ):
        value = text(options, key)
        if value:
            env[var] = value

    if options.get("mqtt_from_home_assistant", True):
        service = supervisor_mqtt()
        if service:
            host = mqtt_host(service)
            env["KEYSTONE_MQTT_HOST"] = host
            env["KEYSTONE_MQTT_PORT"] = str(service.get("port") or 1883)
            if service.get("username"):
                env["KEYSTONE_MQTT_USERNAME"] = str(service["username"])
            if service.get("password"):
                env["KEYSTONE_MQTT_PASSWORD"] = str(service["password"])
            log(f"Publishing events to Home Assistant's MQTT broker at {host} (topic keystone/events/<camera>).")
        else:
            log("No MQTT broker found in Home Assistant; MQTT events are off unless config.yaml sets one.")

    # Ollama request settings. Keystone gives each live event a time limit, from Protect's
    # request to its answer (120 s unless raised; patch-keystone.py makes it settable), and
    # the description has to arrive within it. A slow Ollama server needs a longer limit
    # and fewer, smaller frames per event.
    limit = number(options, "event_time_limit", 120)
    env["KEYSTONE_LIVE_EVENT_BUDGET"] = str(limit)
    timeout = number(options, "vision_timeout", 100)
    env["KEYSTONE_VISION_TIMEOUT"] = str(timeout)
    env["KEYSTONE_VISION_MAX_FRAMES"] = str(number(options, "vision_max_frames", 3))
    env["KEYSTONE_VISION_KEEP_ALIVE"] = text(options, "vision_keep_alive") or "5m"
    max_image_side = number(options, "vision_max_image_side", 960)

    configure_acceleration(options, env)
    write_config_overrides(max_image_side)
    prepare_config_dir()

    memory = total_memory_gb()
    if memory and memory < LOW_MEMORY_GB and env["KEYSTONE_EMBEDDINGS_QUANTIZATION"] == "fp32":
        log(
            f"This machine has {memory:.0f} GB of RAM. If Keystone is killed while it loads its "
            "models (status 137), set 'Search model precision' to int8."
        )

    source, provider = configure_vision_provider(options, env)
    if source is None:
        log("Event descriptions off. To turn them on, choose a 'Description provider', and for "
            "Ollama set 'Server URL'. Search, detections, faces and number plates still run.")
    else:
        frames = env["KEYSTONE_VISION_MAX_FRAMES"]
        loaded = f", model kept loaded {env['KEYSTONE_VISION_KEEP_ALIVE']}" if provider == "ollama" else ""
        log(f"Event descriptions from {source}: {frames} frame{'' if frames == '1' else 's'} of at most "
            f"{max_image_side} px, {timeout} s timeout{loaded}; each event has {limit} s in total.")
        if timeout > limit - 10:
            log(f"The {limit} s event time limit runs out before the {timeout} s description timeout, "
                "so the timeout has no effect; if the description takes longer, the whole event fails. "
                "Raise 'Event time limit' to allow longer.")
    log(f"Protect controller {controller}; dashboard on {env['KEYSTONE_WEB_BIND_HOST']}:8088; "
        f"AI Port {'on' if env['KEYSTONE_AIPORT_ENABLED'] == 'true' else 'off'}.")
    log(f"Face recognition {'on' if env['KEYSTONE_FACES_ENABLED'] == 'true' else 'off'}; "
        f"number plates {'on' if env['KEYSTONE_LPR_ENABLED'] == 'true' else 'off'}; "
        f"face enhancement {enhancement}.")
    log(f"Speech to text {speech_to_text}.")
    os.execve(UPSTREAM_ENTRYPOINT, [UPSTREAM_ENTRYPOINT], env)


if __name__ == "__main__":
    main()
