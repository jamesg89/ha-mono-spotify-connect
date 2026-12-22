"""Voice control: spoken names, script syncing and the pull command, without Spotify or Home Assistant.

Run: python3 tests/test_voice.py   (needs `pip install -r mono_spotify_connect/app/requirements.txt`)
"""
import asyncio
import io
import json
import signal
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mono_spotify_connect" / "app"))
import main  # noqa: E402
import voice  # noqa: E402

# --- spoken names for James's zones, without changing any configured name ---
assert voice.spoken_names("Whole Home (all speakers)") == [
    "Whole Home Sonos", "Whole House Sonos", "Sonos Everywhere"]
assert voice.spoken_names("Kitchen") == ["Kitchen Sonos", "Sonos in the Kitchen"]
assert voice.spoken_names("Bedrooms and Baths") == [
    "Bedroom Sonos", "Sonos in the Bedroom", "Bathroom Sonos", "Sonos in the Bathroom",
    "Bedroom and Bathroom Sonos"]
assert voice.spoken_names("Living Room") == ["Living Room Sonos", "Sonos in the Living Room"]
assert voice.spoken_names("Kitchen", "Cook Music, Pantry") == ["Cook Music", "Pantry"]

# --- the base image hides SUPERVISOR_TOKEN from anything not started through with-contenv ---
run_sh = Path(main.__file__).parent.parent / "run.sh"
assert run_sh.read_text().startswith("#!/command/with-contenv sh\n")

# --- a name used by two zones goes to the first one ---
plan = voice.plan_scripts([("A", "a", ["Patio"]), ("B", "b", ["patio", "Yard"])], "x_msc", "app_stdin")
assert {k: v["sequence"][0]["data"]["input"]["zone"] for k, v in plan.items()} == {
    "mono_voice_patio": "a", "mono_voice_yard": "b"}

# --- commands ---
assert voice.parse_command('{"zone": "kitchen"}\n') == "kitchen"
assert voice.parse_command('"{\\"zone\\": \\"kitchen\\"}"') == "kitchen"
assert voice.parse_command("nonsense") is None and voice.parse_command("[1]") is None


# --- script syncing against a fake Home Assistant ---
class FakeHA(BaseHTTPRequestHandler):
    scripts: dict = {"mono_voice_kitchen_sonos": {"alias": "edited by James"}}

    def reply(self, code, body=None):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        key = self.path.rsplit("/", 1)[-1]
        if self.path == "/addons/self/info":
            self.reply(200, {"data": {"slug": "x_msc"}})
        elif self.path.endswith("/services"):
            self.reply(200, [{"domain": "hassio", "services": {"addon_stdin": {}, "app_stdin": {}}}])
        else:
            self.reply(200 if key in self.scripts else 404, self.scripts.get(key))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.scripts[self.path.rsplit("/", 1)[-1]] = body
        self.reply(200, {"result": "ok"})

    def do_DELETE(self):
        self.reply(200 if self.scripts.pop(self.path.rsplit("/", 1)[-1], None) else 400)

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
threading.Thread(target=server.serve_forever, daemon=True).start()
voice.os.environ["SUPERVISOR_TOKEN"] = "t"
real_request = voice._request
voice._request = lambda method, url, body=None: real_request(
    method, url.replace("http://supervisor/core", "http://supervisor")
               .replace("http://supervisor", f"http://127.0.0.1:{server.server_port}"), body)
state = Path(tempfile.mkdtemp()) / "voice_scripts.json"
zones = [(n, main.slugify(n), voice.spoken_names(n)) for n in
         ("Whole Home (all speakers)", "Kitchen", "Bedrooms and Baths", "Living Room")]
voice.sync_scripts(zones, True, state)
assert len(FakeHA.scripts) == 12
assert FakeHA.scripts["mono_voice_kitchen_sonos"] == {"alias": "edited by James"}, "must not overwrite"
assert FakeHA.scripts["mono_voice_bathroom_sonos"]["sequence"] == [
    {"action": "hassio.app_stdin", "data": {"app": "x_msc", "input": {"zone": "bedrooms-and-baths"}}}]
voice.sync_scripts([z for z in zones if z[0] != "Living Room"], True, state)
assert len(FakeHA.scripts) == 10, "scripts of a removed zone are deleted"
voice.sync_scripts(zones, False, state)
assert list(FakeHA.scripts) == ["mono_voice_kitchen_sonos"], "only our own scripts are removed"


# --- pulling playback ---
async def pulls():
    main.PULL_RETRY_SECONDS = 0.05
    opts = {"zones": [{"name": "Kitchen", "speakers": "SONOS Kitchen"},
                      {"name": "Living Room", "speakers": "SONOS Living Room"}],
            "stream_port": 1, "mp3_bitrate": 192, "stop_after_pause_seconds": 10,
            "sync_volume": True, "max_volume": 80}
    app = main.App(opts, Path(tempfile.mkdtemp()))
    kitchen, living = app.zones
    sent = []

    async def nothing(*_):
        pass
    app.activate = nothing

    def answer_on(zone, nth):
        def send(sig):
            sent.append((zone.slug, sig))
            if len(sent) == nth:
                asyncio.create_task(zone.handle_event({"PLAYER_EVENT": "playing"}))
        zone.pipeline.signal_source = send

    # A command on stdin reaches the zone; the 2nd try works and stops the retries.
    answer_on(kitchen, 2)
    voice.listen_stdin(app.on_voice_command, io.StringIO('junk\n{"zone": "nope"}\n{"zone": "kitchen"}\n'))
    await asyncio.sleep(0.4)
    assert sent == [("kitchen", signal.SIGUSR1)] * 2, sent
    # Already playing: nothing to do.
    sent.clear()
    await kitchen.pull_playback()
    assert sent == []
    # Paused on this zone: play first.
    answer_on(kitchen, 1)
    await kitchen.handle_event({"PLAYER_EVENT": "paused"})
    await kitchen.pull_playback()
    assert sent == [("kitchen", signal.SIGUSR2)], sent
    # A newer command replaces one that is still retrying.
    sent.clear()
    kitchen.playback = ""
    answer_on(kitchen, 99)
    answer_on(living, 2)
    app.on_voice_command("kitchen")
    await asyncio.sleep(0.01)
    app.on_voice_command("living-room")
    await asyncio.sleep(0.4)
    assert sent == [("kitchen", signal.SIGUSR1), ("living-room", signal.SIGUSR1)], sent

asyncio.run(pulls())
print("PASS: spoken names, script sync, voice commands")
