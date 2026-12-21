# Mono Spotify Connect for Sonos

Pick a zone from the Spotify app's device list (the Connect icon) and the music
plays on that zone's Sonos players, always in **mono**.

## How it works

```
Spotify app ──Connect──▶ librespot (one per zone, inside this add-on)
                              │ raw stereo PCM
                              ▼
                     ffmpeg: L+R summed to ONE channel ─▶ mono MP3
                              │ http://<HA IP>:8193/stream/<zone>.mp3
                              ▼
                     Sonos S1 players (grouped for the zone) play the URL
```

Every stream passes through the ffmpeg mono step, and the encoder writes a
single-channel file, so a stereo signal can't reach the speakers.

## Requirements

- Spotify **Premium** (needed by every Spotify Connect receiver).
- Phone and Home Assistant on the same network as the Sonos players
  (mDNS for Spotify, SSDP/UPnP for Sonos).
- Port 8193 (or your `stream_port`) reachable from the Sonos players.

## Zones

Defaults (edit names to match your Sonos room names):

| Spotify device | Sonos rooms |
|---|---|
| Whole Home (all speakers) | SONOS Kitchen, SONOS Bed & Bath, SONOS Living Room |
| Kitchen | SONOS Kitchen |
| Bedrooms and Baths | SONOS Bed & Bath |
| Living Room | SONOS Living Room |

Whichever zone started most recently wins. If "Whole Home" is playing and someone
picks "Kitchen", the Kitchen player leaves the group and plays Kitchen's stream,
and the other speakers of "Whole Home" stop.

## Things to know

- **Delay:** Sonos buffers a few seconds of the stream, so pause, skip and seek
  take a few seconds to be heard.
- **Soundbar:** starting a zone with the soundbar switches it away from TV audio
  until you change it back.
- **Volume:** the Spotify slider sets the Sonos volume (scaled by `max_volume`).
  Changing volume in the Sonos app does not move the Spotify slider.
- **Mono checks:** open `http://<HA IP>:8193/` to see which zones are active and
  how many Sonos players are listening.

Speakers that aren't on the network yet are skipped with a warning, so a zone
still plays on the speakers it can find.
