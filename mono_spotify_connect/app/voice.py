"""Voice control: named Home Assistant scripts that move Spotify playback to a zone.

Google Home can't start music on a third-party Spotify Connect device, but it can
start Spotify on a Google speaker and it can turn on a Home Assistant script. Each
zone gets one script per spoken name ("Kitchen Sonos", "Sonos in the Kitchen").
A script writes {"zone": "<slug>"} to this add-on's stdin, and the zone then pulls
the current Spotify playback over, through the same path as the Spotify app uses.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("voice")
CORE_API = "http://supervisor/core/api"
SCRIPT_PREFIX = "mono_voice_"
CAST_SEARCH_SECONDS = 8
WHOLE_HOME = re.compile(r"\b(whole|entire|all|everywhere)\b", re.I)
ROOM_WORDS = {"bed": "Bedroom", "beds": "Bedroom", "bedrooms": "Bedroom",
              "bath": "Bathroom", "baths": "Bathroom", "bathrooms": "Bathroom",
              "livingroom": "Living Room"}


def spoken_names(zone_name: str, override: str | None = None) -> list[str]:
    """Names to say for a zone. `override` is the comma-separated voice_names option."""
    if override and override.strip():
        names = [n.strip() for n in override.split(",") if n.strip()]
    elif WHOLE_HOME.search(zone_name):
        names = ["Whole Home Sonos", "Whole House Sonos", "Sonos Everywhere"]
    else:
        rooms = [r.strip() for r in re.split(r"\s*(?:,|&|\band\b)\s*", zone_name, flags=re.I)
                 if r.strip()]
        rooms = [ROOM_WORDS.get(r.lower(), r) for r in rooms]
        names = [n for r in rooms for n in (f"{r} Sonos", f"Sonos in the {r}")]
        if len(rooms) > 1:
            names.append(" and ".join(rooms) + " Sonos")
    return list(dict.fromkeys(names))


def script_id(name: str) -> str:
    return SCRIPT_PREFIX + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def plan_scripts(zones: list[tuple[str, str, list[str]]], addon: str, action: str) -> dict[str, dict]:
    """zones: (zone name, slug, spoken names). A name used twice belongs to the first zone."""
    field = "app" if action.endswith("app_stdin") else "addon"
    plan: dict[str, dict] = {}
    for zone_name, slug, names in zones:
        for name in names:
            key = script_id(name)
            if key in plan:
                log.warning("Spoken name '%s' is used by more than one zone; ignoring it for '%s'",
                            name, zone_name)
                continue
            plan[key] = {
                "alias": name,
                "description": f"Moves Spotify to '{zone_name}'. Made by the Mono Spotify Connect add-on.",
                "icon": "mdi:speaker-wireless",
                "sequence": [{"action": f"hassio.{action}",
                              "data": {field: addon, "input": {"zone": slug}}}],
            }
    return plan


# ---- Home Assistant API -----------------------------------------------------
def _request(method: str, url: str, body: dict | None = None):
    req = urllib.request.Request(
        url, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['SUPERVISOR_TOKEN']}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read() or b"null")


def sync_scripts(zones: list[tuple[str, str, list[str]]], enabled: bool, state_file: Path) -> None:
    """Create missing scripts and delete ones this add-on made that are no longer wanted.

    Existing scripts are left alone, so edits made in Home Assistant survive.
    """
    made = set(json.loads(state_file.read_text())) if state_file.exists() else set()
    if not enabled and not made:
        return
    plan: dict[str, dict] = {}
    if enabled:
        addon = _request("GET", "http://supervisor/addons/self/info")["data"]["slug"]
        services = {d["domain"]: d["services"] for d in _request("GET", f"{CORE_API}/services")}
        action = "app_stdin" if "app_stdin" in services.get("hassio", {}) else "addon_stdin"
        plan = plan_scripts(zones, addon, action)

    def save() -> None:
        state_file.write_text(json.dumps(sorted(made)))

    for key in sorted(made - set(plan)):
        try:
            _request("DELETE", f"{CORE_API}/config/script/config/{key}")
        except urllib.error.HTTPError as err:
            if err.code not in (400, 404):  # already deleted by hand
                raise
        made.discard(key)
        save()
    created = 0
    for key, config in plan.items():
        try:
            _request("GET", f"{CORE_API}/config/script/config/{key}")
            continue
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise
        _request("POST", f"{CORE_API}/config/script/config/{key}", config)
        made.add(key)
        save()
        created += 1
    log.info("voice scripts ready: %d total, %d new", len(plan), created)


async def sync_scripts_when_ready(zones, enabled: bool, state_file: Path) -> None:
    if not os.environ.get("SUPERVISOR_TOKEN"):
        log.error("No SUPERVISOR_TOKEN, so the voice scripts can't be created in Home Assistant")
        return
    delay = 5
    while True:
        try:
            await asyncio.to_thread(sync_scripts, zones, enabled, state_file)
            return
        except Exception as err:  # noqa: BLE001 - Home Assistant may still be starting
            if delay > 300:
                log.error("Could not set up the voice scripts in Home Assistant: %s", err)
                return
            log.info("Home Assistant is not ready for the voice scripts (%s), retrying in %d s",
                     err, delay)
            await asyncio.sleep(delay)
            delay *= 2


# ---- commands from Home Assistant ---------------------------------------------
def parse_command(line: str) -> str | None:
    """Zone slug from one stdin line, or None. Supervisor may JSON-encode the text twice."""
    try:
        data = json.loads(line)
        if isinstance(data, str):
            data = json.loads(data)
    except ValueError:
        return None
    zone = data.get("zone") if isinstance(data, dict) else None
    return zone if isinstance(zone, str) else None


def listen_stdin(on_zone, stream=None) -> None:
    """Call on_zone(slug) in the event loop for every command line on stdin."""
    loop = asyncio.get_running_loop()

    def reader() -> None:
        for line in stream or sys.stdin:
            if not line.strip():
                continue
            slug = parse_command(line)
            if slug is None:
                log.warning("Ignoring unknown command: %.200s", line.strip())
            else:
                loop.call_soon_threadsafe(on_zone, slug)

    threading.Thread(target=reader, daemon=True, name="stdin").start()


# ---- Google speakers on the network -------------------------------------------
async def find_google_speakers(seconds: float = CAST_SEARCH_SECONDS) -> list[dict]:
    """Google Cast devices and speaker groups announced on the local network."""
    from zeroconf import ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

    names: set[str] = set()

    def changed(zeroconf, service_type, name, state_change) -> None:
        if state_change is not ServiceStateChange.Removed:
            names.add(name)

    kind = "_googlecast._tcp.local."
    found = []
    async with AsyncZeroconf() as azc:
        browser = AsyncServiceBrowser(azc.zeroconf, kind, handlers=[changed])
        await asyncio.sleep(seconds)
        await browser.async_cancel()
        for name in sorted(names):
            info = AsyncServiceInfo(kind, name)
            if await info.async_request(azc.zeroconf, 3000):
                props = info.decoded_properties
                found.append({"name": props.get("fn") or name.removesuffix("." + kind),
                              "model": props.get("md") or "unknown",
                              "ip": next(iter(info.parsed_addresses()), "")})
    return found
