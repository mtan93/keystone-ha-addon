"""Build-time patches to Keystone's worker (keystone/worker.py).

1. The add-on can set the time limit for live events. Keystone gives each live event
   (Protect's recognizeKeyFrames request) a fixed 120 seconds, from Protect's request to
   Keystone's answer, with the event description included. A slow Ollama server needs longer.
   After this patch, the limit comes from KEYSTONE_LIVE_EVENT_BUDGET, and stays 120 seconds
   when that is unset.

2. Keystone uses a clip that Protect cuts short. Protect sometimes stops sending an event's
   clip before the length it announced, and then answers the retries with HTTP 503. It sends
   the same event again each time Keystone reconnects, and it fails the same way every time.
   After this patch, when every try fails and at least half of the clip arrived, Keystone
   re-packs the part it received with ffmpeg and reads the event's frames from that.

The build fails if the code a patch changes isn't found, so a Keystone update can't silently
drop either of them.
"""

import importlib.util
import py_compile
import sys
from pathlib import Path

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(importlib.util.find_spec("keystone.worker").origin)
source = path.read_text(encoding="utf-8")

FETCH_MEDIA = '''\
    async def _fetch_media(self, url: str) -> tuple[bytes, Mapping[str, str]]:
        assert self._session is not None
        path = urlsplit(url).path
        is_video_export = path == "/internal/aiprocessors/video/export"
        delays = self._export_retry_delays if is_video_export else (0.0,)
        last_err: Exception | None = None
        for attempt, delay in enumerate(delays, start=1):
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                async with self._session.get(
                    url, headers=self._controller_headers(), allow_redirects=False
                ) as resp:
                    if resp.status == 200:
                        return await resp.read(), resp.headers
                    err = MediaFetchError(path, resp.status)
                    retryable = (
                        (is_video_export and resp.status == 404)
                        or resp.status == 429
                        or resp.status >= 500
                    )
                    if not retryable or attempt >= len(delays):
                        raise err
                    last_err = err
            except (aiohttp.ClientError, TimeoutError) as exc:
                if not is_video_export or attempt >= len(delays):
                    raise
                last_err = exc
            LOG.warning(
                "Transient media fetch failure for %s (attempt %d/%d): %s",
                path,
                attempt,
                len(delays),
                last_err,
            )
        assert last_err is not None
        raise last_err
'''

FETCH_MEDIA_PATCHED = '''\
    async def _fetch_media(self, url: str) -> tuple[bytes, Mapping[str, str]]:
        assert self._session is not None
        path = urlsplit(url).path
        is_video_export = path == "/internal/aiprocessors/video/export"
        delays = self._export_retry_delays if is_video_export else (0.0,)
        last_err: Exception | None = None
        # The longest clip Protect cut short: (bytes received, Content-Length, headers).
        partial: tuple[bytes, int | None, Mapping[str, str]] | None = None
        for attempt, delay in enumerate(delays, start=1):
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                async with self._session.get(
                    url, headers=self._controller_headers(), allow_redirects=False
                ) as resp:
                    if resp.status == 200:
                        if not is_video_export:
                            return await resp.read(), resp.headers
                        received = bytearray()
                        try:
                            async for chunk in resp.content.iter_chunked(1 << 16):
                                received.extend(chunk)
                        except (aiohttp.ClientError, TimeoutError):
                            if received and (partial is None or len(received) > len(partial[0])):
                                partial = (bytes(received), resp.content_length, resp.headers)
                            raise
                        return bytes(received), resp.headers
                    err = MediaFetchError(path, resp.status)
                    retryable = (
                        (is_video_export and resp.status == 404)
                        or resp.status == 429
                        or resp.status >= 500
                    )
                    if not retryable:
                        raise err
                    last_err = err
            except (aiohttp.ClientError, TimeoutError) as exc:
                if not is_video_export:
                    raise
                last_err = exc
            if attempt >= len(delays):
                break
            LOG.warning(
                "Transient media fetch failure for %s (attempt %d/%d): %s",
                path,
                attempt,
                len(delays),
                last_err,
            )
        assert last_err is not None
        if partial is not None:
            clip = await self._repair_partial_clip(*partial[:2])
            if clip is not None:
                return clip, partial[2]
        raise last_err

    async def _repair_partial_clip(self, data: bytes, expected: int | None) -> bytes | None:
        """Re-pack the part of a clip Protect cut short, so that its frames can be read.

        Needs at least half of the clip. Returns None when it can't be read, for example
        when the cut removed the MP4 index at the end of the file.
        """
        sent = f"{len(data)} of {expected if expected else 'unknown'} bytes"
        if expected and len(data) < expected // 2:
            LOG.warning("Protect cut the clip short (%s); too little arrived to use", sent)
            return None
        detail = ""
        with tempfile.TemporaryDirectory(prefix="keystone-clip-") as tmpdir:
            src = Path(tmpdir) / "partial.mp4"
            dst = Path(tmpdir) / "clip.mp4"
            src.write_bytes(data)
            # Keep the sound when it can be copied; the frames are what matters.
            for streams in (("-map", "0:v?", "-map", "0:a?"), ("-map", "0:v")):
                proc = await asyncio.create_subprocess_exec(
                    self.config.ffmpeg_path,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "mp4",
                    "-i",
                    str(src),
                    *streams,
                    "-c",
                    "copy",
                    "-f",
                    "mp4",
                    str(dst),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, stderr = await proc.communicate()
                if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
                    clip = dst.read_bytes()
                    LOG.warning("Protect cut the clip short (%s); using the part that arrived", sent)
                    return clip
                lines = stderr.decode("utf-8", "ignore").strip().splitlines()
                detail = lines[-1][:200] if lines else f"ffmpeg exit {proc.returncode}"
        LOG.warning("Protect cut the clip short (%s); the part that arrived can't be read: %s", sent, detail)
        return None
'''

edits = [
    # 1. Time limit for live events.
    ("import math\n", "import math\nimport os\n"),
    (
        "_RETRO_EXEC_BUDGET_S = 300.0\n",
        "_RETRO_EXEC_BUDGET_S = 300.0\n"
        "# Time limit for one live event, from admission. Set by the Home Assistant add-on.\n"
        '_LIVE_EVENT_BUDGET_S = float(os.environ.get("KEYSTONE_LIVE_EVENT_BUDGET") or 120.0)\n',
    ),
    (
        '                op = "recognizeKeyFrames"\n                budget = 120.0\n',
        '                op = "recognizeKeyFrames"\n                budget = _LIVE_EVENT_BUDGET_S\n',
    ),
    (
        '                op = "describeImage"\n                budget = 120.0\n',
        '                op = "describeImage"\n                budget = _LIVE_EVENT_BUDGET_S\n',
    ),
    # 2. Clips that Protect cuts short.
    (FETCH_MEDIA, FETCH_MEDIA_PATCHED),
]
for old, new in edits:
    count = source.count(old)
    if count != 1:
        first_line = old.strip().splitlines()[0]
        sys.exit(f"patch-keystone: expected {first_line!r} once in {path}, found it {count} times")
    source = source.replace(old, new)

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)
print(f"patch-keystone: patched {path} (live event time limit, clips cut short)")
