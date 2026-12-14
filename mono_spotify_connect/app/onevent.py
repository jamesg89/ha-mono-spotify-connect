#!/usr/bin/env python3
"""librespot --onevent hook: forward the event's environment to the add-on."""
import json
import os
import urllib.request

KEYS = ("PLAYER_EVENT", "VOLUME", "TRACK_ID", "NAME", "ARTISTS", "POSITION_MS",
        "USER_NAME", "CLIENT_NAME")

url = os.environ.get("MSC_EVENT_URL")
if url:
    body = json.dumps({k: os.environ[k] for k in KEYS if k in os.environ}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:  # noqa: BLE001 - never crash librespot's hook
        pass
