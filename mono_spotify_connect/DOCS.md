# Mono Spotify Connect for Sonos

Pick a zone from the Spotify app's device list (the Connect icon) and the music
plays on that zone's Sonos players, always in **mono**.

## How it works

```
Spotify app ──Connect──▶ librespot (one per zone, inside this add-on)
                              │ raw stereo PCM
                              ▼
                     ffmpeg: L+R summed to ONE channel ─▶ mono MP3
                              │ http://<HA IP>:8097/stream/<zone>.mp3
                              ▼
                     Sonos S1 players (grouped for the zone) play the URL
```

Every stream passes through the ffmpeg mono step, and the encoder writes a
single-channel file, so a stereo signal can't reach the speakers.

## Requirements

- Spotify **Premium** (needed by every Spotify Connect receiver).
- Phone and Home Assistant on the same network as the Sonos players
  (mDNS for Spotify, SSDP/UPnP for Sonos).
- Port 8097 (or your `stream_port`) reachable from the Sonos players.

## Zones

Defaults (edit names to match your Sonos room names):

| Spotify device | Sonos rooms |
|---|---|
| Whole Home (all speakers) | Kitchen, Bedrooms and Baths, Living Room |
| Kitchen | Kitchen |
| Bedrooms and Baths | Bedrooms and Baths |
| Living Room | Living Room |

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
- **Mono checks:** open `http://<HA IP>:8097/` to see which zones are active and
  how many Sonos players are listening.
