"""Mono Spotify Connect for Sonos S1 - add-on entry point.

One librespot instance per zone shows up in Spotify as a Connect device.
Its audio is downmixed to mono MP3 (see pipeline.py) and served at
http://<this host>:<stream_port>/stream/<zone>.mp3. When Spotify starts
playing on a zone, the zone's Sonos players are grouped and told to play
that URL.
"""
from __future__ import annotations

import argparse
import asyncio
import errno
import json
import logging
import os
import re
from pathlib import Path

from pipeline import AudioPipeline
from sonos import SonosManager, name_key

log = logging.getLogger("main")
LIBRESPOT = os.environ.get("LIBRESPOT_BIN", "librespot")
ONEVENT = str(Path(__file__).with_name("onevent.py"))
STOP_AFTER_SESSION_END_SECONDS = 15


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "zone"


class Zone:
    def __init__(self, index: int, cfg: dict, opts: dict, data_dir: Path, app: "App"):
        self.app = app
        self.name = cfg["name"]
        self.slug = slugify(self.name)
        self.speakers = [s.strip() for s in cfg["speakers"].split(",") if s.strip()]
        if not self.speakers:
            raise ValueError(f"Zone '{self.name}' has no speakers")
        self.active = False          # this zone currently owns its Sonos players
        self.volume_pct: int | None = None
        self._stop_timer: asyncio.Task | None = None
        self.log = logging.getLogger(f"zone.{self.slug}")

        cache = data_dir / "librespot" / self.slug
        cache.mkdir(parents=True, exist_ok=True)
        cmd = [
            LIBRESPOT,
            "--name", self.name,
            "--backend", "pipe",           # raw PCM to stdout, no device
            "--format", "S16",
            "--bitrate", "320",
            "--device-type", "speaker",
            "--volume-ctrl", "fixed",      # never attenuate; volume goes to Sonos
            "--initial-volume", "50",
            "--cache", str(cache),
            "--disable-audio-cache",
            "--onevent", ONEVENT,
        ]
        if len(self.speakers) > 1:
            cmd.append("--group")
        if opts.get("log_level") == "debug":
            cmd.append("--verbose")
        self.pipeline = AudioPipeline(
            self.slug, cmd, int(opts["mp3_bitrate"]),
            source_env={
                "MSC_EVENT_URL": f"http://127.0.0.1:{app.port}/internal/event/{self.slug}",
            })

    def stream_url(self, host: str) -> str:
        return f"http://{host}:{self.app.port}/stream/{self.slug}.mp3"

    # ---- events from librespot ---------------------------------------------
    async def handle_event(self, ev: dict) -> None:
        kind = ev.get("PLAYER_EVENT", "")
        self.log.debug("event %s", kind)
        if kind == "playing":
            self._cancel_stop()
            if not self.active:
                self.log.info("Spotify started playing on '%s', starting Sonos", self.name)
                started = asyncio.get_running_loop().time()
                await self.app.activate(self)
                self.log.info("Sonos start for '%s' took %.1f s", self.name,
                              asyncio.get_running_loop().time() - started)
        elif kind == "paused":
            self._schedule_stop(self.app.opts["stop_after_pause_seconds"], "paused")
        elif kind in ("stopped", "session_disconnected"):
            self._schedule_stop(STOP_AFTER_SESSION_END_SECONDS, kind)
        elif kind == "volume_changed" and "VOLUME" in ev:
            pct = round(int(ev["VOLUME"]) / 65535 * self.app.opts["max_volume"])
            self.volume_pct = pct
            if self.active and self.app.opts["sync_volume"]:
                await self.app.safe(self.app.sonos.set_volume(self.speakers, pct),
                                    f"set volume {pct}% on {self.name}")

    def _cancel_stop(self) -> None:
        if self._stop_timer:
            self._stop_timer.cancel()
            self._stop_timer = None

    def _schedule_stop(self, seconds: int, why: str) -> None:
        if not self.active:
            return
        self._cancel_stop()

        async def later():
            await asyncio.sleep(seconds)
            self.log.info("%s for %ss, stopping Sonos", why, seconds)
            self._stop_timer = None
            await self.app.deactivate(self, stop_players=self.speakers)

        self._stop_timer = asyncio.create_task(later())


class App:
    def __init__(self, opts: dict, data_dir: Path):
        self.opts = opts
        self.port = int(opts["stream_port"])
        self.sonos = SonosManager()
        self.zones = [Zone(i, z, opts, data_dir, self) for i, z in enumerate(opts["zones"])]
        slugs = [z.slug for z in self.zones]
        if len(set(slugs)) != len(slugs):
            raise ValueError("Zone names must be unique")
        self.by_slug = {z.slug: z for z in self.zones}
        self._lock = asyncio.Lock()

    async def safe(self, coro, what: str) -> None:
        try:
            await coro
        except Exception as err:  # noqa: BLE001
            log.error("Failed to %s: %s", what, err)

    # ---- zone ownership ----------------------------------------------------
    async def activate(self, zone: Zone) -> None:
        """Newest zone wins: any active zone sharing a speaker is released."""
        async with self._lock:
            mine = {name_key(s) for s in zone.speakers}
            for other in self.zones:
                if other is zone or not other.active:
                    continue
                theirs = {name_key(s) for s in other.speakers}
                if theirs & mine:
                    leftover = [s for s in other.speakers if name_key(s) not in mine]
                    log.info("'%s' takes over from '%s'", zone.name, other.name)
                    await self._deactivate_locked(other, stop_players=leftover)
            host = self.opts.get("stream_host") or None
            url_for_host = (lambda detected: zone.stream_url(host or detected))
            zone.active = True
            try:
                await self.sonos.group_and_play(zone.speakers, url_for_host, zone.name)
            except Exception as err:  # noqa: BLE001
                zone.active = False
                log.error("Could not start Sonos for '%s': %s", zone.name, err)
                return
            if zone.volume_pct is not None and self.opts["sync_volume"]:
                await self.safe(self.sonos.set_volume(zone.speakers, zone.volume_pct),
                                f"set volume on {zone.name}")

    async def deactivate(self, zone: Zone, stop_players: list[str]) -> None:
        async with self._lock:
            await self._deactivate_locked(zone, stop_players)

    async def _deactivate_locked(self, zone: Zone, stop_players: list[str]) -> None:
        zone._cancel_stop()
        zone.active = False
        if stop_players:
            await self.safe(self.sonos.stop(stop_players), f"stop {stop_players}")

    # ---- HTTP server (stream + internal events) -----------------------------
    async def handle_http(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            writer.close()
            return
        lines = head.decode(errors="replace").split("\r\n")
        try:
            method, path, _ = lines[0].split(" ", 2)
        except ValueError:
            writer.close()
            return
        headers = {k.strip().lower(): v.strip() for k, _, v in
                   (ln.partition(":") for ln in lines[1:] if ":" in ln)}
        peer = (writer.get_extra_info("peername") or ("?",))[0]
        try:
            if path.startswith("/internal/event/") and method == "POST":
                await self._handle_event_req(path, headers, reader, writer, peer)
            elif path.startswith("/stream/") and method in ("GET", "HEAD"):
                await self._handle_stream(path, method, writer, peer)
            elif path == "/" and method == "GET":
                body = json.dumps({z.name: {"active": z.active,
                                            "listeners": z.pipeline.listener_count,
                                            "speakers": z.speakers} for z in self.zones},
                                  indent=2).encode()
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                             b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
            else:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    async def _handle_event_req(self, path, headers, reader, writer, peer):
        if peer not in ("127.0.0.1", "::1"):
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return
        zone = self.by_slug.get(path.rsplit("/", 1)[-1])
        body = await reader.readexactly(int(headers.get("content-length", "0")))
        writer.write(b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
        if zone:
            asyncio.create_task(zone.handle_event(json.loads(body or b"{}")))

    async def _handle_stream(self, path, method, writer, peer):
        slug = path.split("?")[0].rsplit("/", 1)[-1].removesuffix(".mp3")
        zone = self.by_slug.get(slug)
        if not zone:
            writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            return
        # Plain HTTP/1.0-style endless body: no chunked encoding, which older
        # Sonos firmware handles poorly for live MP3.
        writer.write(
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: audio/mpeg\r\n"
            b"Cache-Control: no-cache, no-store\r\n"
            b"Connection: close\r\n"
            + f"icy-name: {zone.name} (mono)\r\n\r\n".encode())
        await writer.drain()
        if method == "HEAD":
            return
        log.info("stream '%s' opened by %s", zone.name, peer)
        q = zone.pipeline.subscribe()
        try:
            while True:
                writer.write(await q.get())
                await writer.drain()
        finally:
            zone.pipeline.unsubscribe(q)
            log.info("stream '%s' closed by %s", zone.name, peer)

    async def run(self) -> None:
        try:
            server = await asyncio.start_server(self.handle_http, host="0.0.0.0", port=self.port)
        except OSError as err:
            if err.errno == errno.EADDRINUSE:
                raise SystemExit(
                    f"Stream port {self.port} is already used by something else on this host "
                    f"(Music Assistant uses 8097, for example). Pick another 'Stream port' "
                    f"in the add-on's Configuration tab and restart.") from None
            raise
        log.info("stream server on port %d", self.port)
        for z in self.zones:
            log.info("zone '%s' -> %s", z.name, ", ".join(z.speakers))
            z.pipeline.start()
        # Find the Sonos players now, so the first play doesn't wait for a network search.
        asyncio.create_task(self.safe(self.sonos.discover(), "search for Sonos players"))
        async with server:
            await server.serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--options", default="/data/options.json")
    ap.add_argument("--data", default="/data")
    args = ap.parse_args()
    opts = json.loads(Path(args.options).read_text())
    logging.basicConfig(level=opts.get("log_level", "info").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("soco").setLevel(logging.WARNING)
    asyncio.run(App(opts, Path(args.data)).run())


if __name__ == "__main__":
    main()
