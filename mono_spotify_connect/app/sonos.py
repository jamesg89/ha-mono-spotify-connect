"""Blocking Sonos (S1 / UPnP) control via SoCo. Call through SonosManager's async wrappers."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import threading

import soco

log = logging.getLogger("sonos")


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


class SonosManager:
    def __init__(self) -> None:
        self._by_name: dict[str, soco.SoCo] = {}
        self._lock = threading.Lock()  # SoCo grouping calls must not interleave

    # ---- discovery ---------------------------------------------------------
    def _discover(self) -> None:
        found = soco.discover(timeout=5, allow_network_scan=True) or set()
        self._by_name = {p.player_name.strip().lower(): p for p in found}
        log.info("found Sonos players: %s",
                 ", ".join(sorted(p.player_name for p in found)) or "none")

    def resolve(self, spec: str) -> soco.SoCo:
        spec = spec.strip()
        if _is_ip(spec):
            return soco.SoCo(spec)
        key = spec.lower()
        if key not in self._by_name:
            self._discover()
        if key not in self._by_name:
            raise LookupError(f"No Sonos player named '{spec}' found. "
                              f"Known: {sorted(self._by_name)}")
        return self._by_name[key]

    def resolve_all(self, specs: list[str]) -> list[soco.SoCo]:
        """Resolve every speaker that can be found; skip (and log) the rest."""
        players, missing = [], []
        for s in specs:
            try:
                players.append(self.resolve(s))
            except Exception as err:  # noqa: BLE001
                missing.append(s)
                log.warning("skipping speaker '%s': %s", s, err)
        if not players:
            raise LookupError(f"none of the speakers {specs} were found")
        return players

    @staticmethod
    def local_ip_towards(player: soco.SoCo) -> str:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((player.ip_address, 1400))
            return s.getsockname()[0]

    # ---- blocking actions --------------------------------------------------
    def _group_and_play(self, specs: list[str], url_for_host, title: str) -> None:
        with self._lock:
            players = self.resolve_all(specs)
            coord = players[0]
            wanted = {p.uid for p in players}
            # Coordinator must lead a group containing only our players.
            if coord.group.coordinator.uid != coord.uid or any(
                    m.uid not in wanted for m in coord.group.members):
                coord.unjoin()
            for p in players[1:]:
                if p.group is None or p.group.coordinator.uid != coord.uid:
                    p.join(coord)
            for m in list(coord.group.members):
                if m.uid not in wanted:
                    m.unjoin()
            url = url_for_host(self.local_ip_towards(coord))
            log.info("playing %s on %s", url, ", ".join(p.player_name for p in players))
            coord.play_uri(url, title=title)

    def _stop(self, specs: list[str]) -> None:
        with self._lock:
            for p in self.resolve_all(specs):
                try:
                    if p.is_coordinator:
                        p.stop()
                except Exception as err:  # noqa: BLE001
                    log.debug("stop %s: %s", p.player_name, err)

    def _set_volume(self, specs: list[str], percent: int) -> None:
        players = self.resolve_all(specs)
        if len(players) == 1:
            players[0].volume = percent
        else:
            players[0].group.volume = percent

    def _currently_playing_uri(self, specs: list[str]) -> str:
        coord = self.resolve(specs[0])
        return (coord.get_current_track_info() or {}).get("uri", "")

    # ---- async wrappers ----------------------------------------------------
    async def group_and_play(self, specs, url_for_host, title):
        await asyncio.to_thread(self._group_and_play, specs, url_for_host, title)

    async def stop(self, specs):
        await asyncio.to_thread(self._stop, specs)

    async def set_volume(self, specs, percent):
        await asyncio.to_thread(self._set_volume, specs, percent)

    async def currently_playing_uri(self, specs):
        return await asyncio.to_thread(self._currently_playing_uri, specs)
