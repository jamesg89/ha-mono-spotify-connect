"""End-to-end check without Spotify or Sonos hardware.

A fake librespot writes stereo PCM (left 440 Hz, right 1000 Hz) and fires
'playing', 'volume_changed', 'paused'. Sonos calls are recorded instead of sent.
Asserts the HTTP stream is 1-channel MP3 containing both tones, and that
play / volume / stop reach the Sonos layer.  Run: python3 tests/test_pipeline_mono.py
Needs ffmpeg/ffprobe and `pip install soco`.
"""
import asyncio, cmath, json, logging, math, os, struct, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "mono_spotify_connect" / "app"))
os.environ["LIBRESPOT_BIN"] = str(HERE / "fake_librespot.py")
import main, sonos  # noqa: E402

calls = []
async def gp(self, specs, url_for_host, title): calls.append(("play", specs, url_for_host("10.0.0.5"), title))
async def st(self, specs): calls.append(("stop", specs))
async def sv(self, specs, pct): calls.append(("vol", specs, pct))
sonos.SonosManager.group_and_play, sonos.SonosManager.stop, sonos.SonosManager.set_volume = gp, st, sv

OPTS = {"zones": [{"name": "Kitchen", "speakers": "Kitchen"}], "stream_port": 18097, "stream_host": "",
        "mp3_bitrate": 192, "stop_after_pause_seconds": 10, "sync_volume": True, "max_volume": 80,
        "log_level": "info"}

async def run(out: Path):
    app = main.App(OPTS, Path(tempfile.mkdtemp()))
    task = asyncio.create_task(app.run())
    await asyncio.sleep(1.5)
    r, w = await asyncio.open_connection("127.0.0.1", OPTS["stream_port"])
    w.write(b"GET /stream/kitchen.mp3 HTTP/1.1\r\nHost: x\r\n\r\n"); await w.drain()
    await r.readuntil(b"\r\n\r\n")
    data, loop = b"", asyncio.get_running_loop()
    end = loop.time() + 6
    while loop.time() < end:
        data += await r.read(65536)
    out.write_bytes(data)
    await asyncio.sleep(9)
    task.cancel()

def tone_power(pcm, f):
    seg = pcm[44100:44100 + 8820]
    return abs(sum(x * cmath.exp(-2j * math.pi * f * i / 44100) for i, x in enumerate(seg))) / len(seg)

if __name__ == "__main__":
    logging.basicConfig(level="INFO")
    out = Path(tempfile.mkdtemp()) / "out.mp3"
    asyncio.run(run(out))
    info = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)]))["streams"][0]
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out), "-f", "s16le", "-"])
    pcm = struct.unpack("<%dh" % (len(raw) // 2), raw)
    assert info["channels"] == 1, info
    assert tone_power(pcm, 440) > 1000 and tone_power(pcm, 1000) > 1000, "L or R missing from mono mix"
    assert [c[0] for c in calls] == ["play", "vol", "stop"], calls
    print("PASS: mono stream, both channels mixed, Sonos calls:", calls)
