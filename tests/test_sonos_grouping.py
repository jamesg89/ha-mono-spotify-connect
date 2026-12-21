"""Zone grouping logic against fake Sonos players (no network).

Run: python3 tests/test_sonos_grouping.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mono_spotify_connect" / "app"))
import sonos  # noqa: E402


class Group:
    def __init__(self, coordinator):
        self.coordinator, self.members = coordinator, {coordinator}


class FakePlayer:
    def __init__(self, name, ip):
        self.player_name, self.ip_address, self.uid = name, ip, "RINCON_" + name
        self.group = Group(self)
        self.playing = None

    @property
    def is_coordinator(self):
        return self.group.coordinator is self

    def unjoin(self):
        old = self.group
        if len(old.members) == 1:
            return
        old.members.discard(self)
        if old.coordinator is self:  # Sonos hands the group to another member
            new = next(iter(old.members))
            old.coordinator = new
            new.playing = self.playing
        self.group, self.playing = Group(self), None

    def join(self, master):
        self.unjoin()
        self.group.members.discard(self)
        self.group = master.group
        master.group.members.add(self)
        self.playing = None

    def play_uri(self, uri, title=""):
        self.playing = uri

    def stop(self):
        self.playing = None


K, B, L = (FakePlayer("SONOS Kitchen", "10.0.0.2"), FakePlayer("SONOS Bed & Bath", "10.0.0.3"),
           FakePlayer("SONOS Living Room", "10.0.0.4"))
m = sonos.SonosManager()
m._discover = lambda: None
m._by_name = {sonos.name_key(p.player_name): p for p in (K, B, L)}
m.local_ip_towards = staticmethod(lambda p: "10.0.0.9")
WHOLE = ["SONOS Kitchen", "SONOS Bed & Bath", "SONOS Livingroom"]  # note: "Livingroom"


def members(p):
    return sorted(x.player_name for x in p.group.members)


# Name matching ignores spaces/punctuation/case
assert m.resolve("SONOS Livingroom") is L and m.resolve("sonos bed and bath".replace(" and ", " & ")) is B

# 1. Whole Home from all-standalone: one group led by Kitchen, playing the stream
m._group_and_play(WHOLE, lambda h: f"http://{h}/whole.mp3", "Whole Home")
assert members(K) == members(B) == members(L) == ["SONOS Bed & Bath", "SONOS Kitchen", "SONOS Living Room"]
assert K.is_coordinator and K.playing == "http://10.0.0.9/whole.mp3"

# 2. Kitchen takes over: app stops the Whole Home leftovers, then plays Kitchen alone
m._stop(["SONOS Bed & Bath", "SONOS Livingroom"])
m._group_and_play(["SONOS Kitchen"], lambda h: "kitchen.mp3", "Kitchen")
assert members(K) == ["SONOS Kitchen"] and K.playing == "kitchen.mp3"
assert B.playing is None and L.playing is None and members(B) == ["SONOS Bed & Bath"]

# 3. Whole Home again while Kitchen plays alone
m._group_and_play(WHOLE, lambda h: "whole.mp3", "Whole Home")
assert len(K.group.members) == 3 and K.playing == "whole.mp3"

# 4. Whole Home when Living Room was leading a group with Bed & Bath
for p in (K, B, L):
    p.unjoin()
B.join(L)
L.playing = "tv"
m._group_and_play(WHOLE, lambda h: "whole.mp3", "Whole Home")
assert K.is_coordinator and len(K.group.members) == 3 and K.playing == "whole.mp3"
assert L.playing is None

# 5. A speaker that isn't found is skipped, the rest still group
del m._by_name[sonos.name_key("SONOS Living Room")]
for p in (K, B, L):
    p.unjoin()
m._group_and_play(WHOLE, lambda h: "whole.mp3", "Whole Home")
assert members(K) == ["SONOS Bed & Bath", "SONOS Kitchen"]
print("PASS: grouping scenarios 1-5")
