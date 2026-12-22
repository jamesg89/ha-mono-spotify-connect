"""Audio pipeline for one zone.

librespot (pipe backend, raw 44.1 kHz s16le stereo on stdout)
    -> real-time pacer (fills gaps with silence so the stream never stalls)
    -> ffmpeg (downmix to ONE channel, encode mono MP3)
    -> broadcast to every HTTP listener (normally one Sonos coordinator)

The only path from Spotify to a speaker goes through the ffmpeg mono step, and
the encoder is told to write a single channel (-ac 1), so a 2+ channel stream
cannot reach Sonos.
"""
from __future__ import annotations

import asyncio
import logging
import os

SAMPLE_RATE = 44100
IN_CHANNELS = 2
BYTES_PER_FRAME = 2 * IN_CHANNELS  # s16le stereo
TICK_SECONDS = 0.02
LEAD_SECONDS = 0.25       # how far ahead of the wall clock we feed the encoder
MAX_BUFFER_SECONDS = 2.0  # PCM we hold from librespot before back-pressuring it


def ffmpeg_mono_cmd(bitrate_kbps: int) -> list[str]:
    """ffmpeg command: stereo s16le on stdin -> mono MP3 on stdout."""
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", str(IN_CHANNELS), "-i", "pipe:0",
        # Equal-weight sum of L and R (0.5 each avoids clipping), one output channel.
        "-af", "pan=mono|c0=0.5*c0+0.5*c1",
        "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", f"{bitrate_kbps}k",
        "-write_xing", "0", "-id3v2_version", "0",
        "-flush_packets", "1",
        "-f", "mp3", "pipe:1",
    ]


class AudioPipeline:
    def __init__(self, name: str, source_cmd: list[str], bitrate_kbps: int,
                 source_env: dict[str, str] | None = None):
        self.name = name
        self.source_cmd = source_cmd
        self.bitrate = bitrate_kbps
        self.source_env = source_env or {}
        self.log = logging.getLogger(f"pipeline.{name}")
        self._listeners: set[asyncio.Queue] = set()
        self._pcm = bytearray()
        self._stopping = False
        self._runner: asyncio.Task | None = None
        self._source: asyncio.subprocess.Process | None = None
        self.last_audio_at = 0.0  # loop time when real (non-silence) PCM was last read

    # ---- listeners ---------------------------------------------------------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._listeners.add(q)
        self.log.info("listener connected (%d total)", len(self._listeners))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)
        self.log.info("listener left (%d total)", len(self._listeners))

    @property
    def listener_count(self) -> int:
        return len(self._listeners)

    def _broadcast(self, chunk: bytes) -> None:
        for q in list(self._listeners):
            if q.full():  # stuck client: drop oldest so it can catch up
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(chunk)

    def signal_source(self, sig: int) -> None:
        if self._source and self._source.returncode is None:
            self._source.send_signal(sig)
        else:
            self.log.warning("librespot is not running, command dropped")

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self._runner = asyncio.create_task(self._supervise(), name=f"pipeline-{self.name}")

    async def stop(self) -> None:
        self._stopping = True
        if self._runner:
            self._runner.cancel()
            try:
                await self._runner
            except asyncio.CancelledError:
                pass

    async def _supervise(self) -> None:
        while not self._stopping:
            try:
                await self._run_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                self.log.exception("pipeline crashed")
            if not self._stopping:
                self.log.warning("restarting pipeline in 3 s")
                await asyncio.sleep(3)

    async def _run_once(self) -> None:
        env = {**os.environ, **self.source_env}
        src = await asyncio.create_subprocess_exec(
            *self.source_cmd, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env)
        self._source = src
        enc = await asyncio.create_subprocess_exec(
            *ffmpeg_mono_cmd(self.bitrate), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        self._pcm.clear()
        tasks = [
            asyncio.create_task(self._read_source(src)),
            asyncio.create_task(self._pace(enc)),
            asyncio.create_task(self._read_encoded(enc)),
            asyncio.create_task(self._log_stream(src.stderr, "source")),
            asyncio.create_task(self._log_stream(enc.stderr, "ffmpeg")),
        ]
        try:
            done, _ = await asyncio.wait(tasks[:3], return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t.exception():
                    raise t.exception()
            self.log.warning("a pipeline process exited")
        finally:
            for t in tasks:
                t.cancel()
            for p in (src, enc):
                if p.returncode is None:
                    p.kill()
                    await p.wait()

    async def _read_source(self, src) -> None:
        limit = int(MAX_BUFFER_SECONDS * SAMPLE_RATE * BYTES_PER_FRAME)
        loop = asyncio.get_running_loop()
        while True:
            if len(self._pcm) >= limit:
                await asyncio.sleep(TICK_SECONDS)  # back-pressure librespot
                continue
            data = await src.stdout.read(16384)
            if not data:
                return
            self._pcm += data
            self.last_audio_at = loop.time()

    async def _pace(self, enc) -> None:
        """Feed the encoder at real-time speed, padding with silence when idle."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        frames_sent = 0
        lead = int(LEAD_SECONDS * SAMPLE_RATE)
        while True:
            due = int((loop.time() - start) * SAMPLE_RATE) + lead - frames_sent
            if due > 0:
                want = due * BYTES_PER_FRAME
                avail = len(self._pcm) - (len(self._pcm) % BYTES_PER_FRAME)
                take = min(want, avail)
                chunk = bytes(self._pcm[:take])
                del self._pcm[:take]
                if take < want:
                    chunk += b"\x00" * (want - take)
                enc.stdin.write(chunk)
                await enc.stdin.drain()
                frames_sent += due
            await asyncio.sleep(TICK_SECONDS)

    async def _read_encoded(self, enc) -> None:
        while True:
            data = await enc.stdout.read(4096)
            if not data:
                return
            self._broadcast(data)

    async def _log_stream(self, stream, label: str) -> None:
        while True:
            line = await stream.readline()
            if not line:
                return
            self.log.info("[%s] %s", label, line.decode(errors="replace").rstrip())
