"""Check Keystone uses a clip that Protect cuts short (keystone/patch-keystone.py, patch 2).

Plays a Protect console that sends part of a clip and closes the connection, then answers
the retries with HTTP 503, the way a UNVR was seen to. Run it with Keystone installed, as CI
does inside the add-on image:

    python3 tests/partial_clip_test.py
"""

import asyncio
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import aiohttp

from keystone.config import Config
from keystone.control import DeviceStateStore
from keystone.notifier import EventNotifier
from keystone.ram_tags import RamTagVocabulary
from keystone.worker import MediaFetchError, WorkerService

EXPORT = "/internal/aiprocessors/video/export"
FFMPEG = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"


def make_clip(folder: Path, name: str, flags: list[str], audio_only: bool = False) -> bytes:
    """Encode a 15-second test clip with the given MP4 layout."""
    out = folder / name
    if audio_only:
        source = ["-f", "lavfi", "-i", "sine=frequency=440:duration=15"]
        codecs = ["-c:a", "aac", "-b:a", "128k"]
    else:
        source = ["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=15", "-t", "15"]
        codecs = ["-c:v", "mpeg4", "-q:v", "4", "-g", "30", "-pix_fmt", "yuv420p"]
    subprocess.run(
        [FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *source, *codecs, *flags, str(out)],
        check=True,
    )
    return out.read_bytes()


class FakeProtect:
    """Answers each request with the next of the given replies.

    A reply is an HTTP status, or (body, sent): a 200 with the whole body's Content-Length,
    of which only the first `sent` bytes are written before the connection closes.
    """

    def __init__(self) -> None:
        self.replies: list = []
        self.requests = 0

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        self.requests += 1
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            writer.write(f"HTTP/1.1 {reply} Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        else:
            body, sent = reply
            writer.write(
                f"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n".encode()
            )
            writer.write(body[:sent])
        await writer.drain()
        writer.close()


async def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    folder = Path(tempfile.mkdtemp())
    index_first = make_clip(folder, "first.mp4", ["-movflags", "+faststart"])
    fragmented = make_clip(folder, "frag.mp4", ["-movflags", "frag_keyframe+empty_moov+default_base_moof"])
    index_last = make_clip(folder, "last.mp4", [])
    sound = make_clip(folder, "sound.mp4", ["-movflags", "+faststart"], audio_only=True)

    protect = FakeProtect()
    server = await asyncio.start_server(protect.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    export_url = f"http://127.0.0.1:{port}{EXPORT}?camera=cam-1&format=mp4"

    cfg = Config(state_dir=folder / "state")
    cfg.resolve_defaults()
    worker = WorkerService(
        cfg,
        DeviceStateStore(cfg.state_dir),
        vision=None,
        embedder=None,
        vocab=RamTagVocabulary(),
        notifier=EventNotifier(cfg.notifier),
        client_ssl_context=None,
        media_fingerprint="0" * 64,
    )
    worker._export_retry_delays = (0.0, 0.01, 0.02)
    worker._session = aiohttp.ClientSession()
    cut = 8366880 / 8655862  # the share of the clip the UNVR sent

    async def fetch(*replies) -> bytes:
        protect.replies = list(replies)
        protect.requests = 0
        data = await worker._fetch_bytes(export_url)
        assert not protect.replies, f"{len(protect.replies)} replies unused"
        return data

    async def frames(clip: bytes, offsets: list[float]) -> None:
        for offset in offsets:
            assert await worker._extract_frame(clip, offset), offset

    try:
        # A whole clip comes back unchanged.
        assert await fetch((index_first, len(index_first))) == index_first
        print("ok: a whole clip is used as sent")

        # Cut short, then 503 twice: the part that arrived is used, frames at its end too.
        for name, clip in (("index first", index_first), ("fragmented", fragmented)):
            data = await fetch((clip, int(len(clip) * cut)), 503, 503)
            assert protect.requests == 3
            await frames(data, [1.0, 7.5, 14.0, 14.9])
            print(f"ok: a clip cut short ({name}) is used, with frames up to the cut")

        # A retry that gets the whole clip wins over the part from before.
        assert await fetch((index_first, len(index_first) // 2), (index_first, len(index_first))) == index_first
        print("ok: a whole clip on a retry is used instead of the part")

        # Sound-only clips (speech to text) are kept too.
        data = await fetch((sound, int(len(sound) * cut)), 503, 503)
        probe = subprocess.run(
            [FFMPEG, "-hide_banner", "-i", "-", "-f", "null", "-"], input=data, capture_output=True
        )
        assert probe.returncode == 0 and b"Audio: aac" in probe.stderr, probe.stderr[-300:]
        print("ok: a sound-only clip cut short is used")

        # When the part can't be used, the error is Protect's, as before.
        for name, replies in (
            ("index at the end", ((index_last, int(len(index_last) * cut)), 503, 503)),
            ("less than half", ((index_first, len(index_first) // 3), 503, 503)),
        ):
            try:
                await fetch(*replies)
            except MediaFetchError as exc:
                assert exc.status == 503
            else:
                raise AssertionError(f"{name}: expected HTTP 503")
            print(f"ok: a clip cut short ({name}) still fails with Protect's error")

        # Other media is not retried or re-packed, as before.
        protect.replies = [(index_first, len(index_first) // 2)]
        try:
            await worker._fetch_bytes(f"http://127.0.0.1:{port}/internal/aiprocessors/image/img1")
        except aiohttp.ClientPayloadError:
            pass
        else:
            raise AssertionError("expected the cut-short image to fail")
        print("ok: other media cut short still fails")
    finally:
        await worker._session.close()
        server.close()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
