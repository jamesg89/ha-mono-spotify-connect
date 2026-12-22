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

## Voice control with Google Home

Google can't start music directly on these zones, because they are Spotify Connect
devices and Google only plays to Google Cast devices. Instead you start the music on a
Google speaker and then move it:

1. "Hey Google, play John Mayer on Spotify"
2. "Hey Google, turn on **Whole Home Sonos**"

The add-on pulls the running Spotify session to the zone. From there it plays exactly as
if you had picked the zone in the Spotify app: same mono stream, grouping and volume.
Use the Spotify app or the Sonos app to pause, skip and change the volume afterwards,
since the Google speaker is no longer the one playing.

### Spoken names

The add-on creates one Home Assistant script per name (`script.mono_voice_...`):

| Zone | Names |
|---|---|
| Whole Home (all speakers) | Whole Home Sonos, Whole House Sonos, Sonos Everywhere |
| Kitchen | Kitchen Sonos, Sonos in the Kitchen |
| Bedrooms and Baths | Bedroom Sonos, Sonos in the Bedroom, Bathroom Sonos, Sonos in the Bathroom, Bedroom and Bathroom Sonos |
| Living Room | Living Room Sonos, Sonos in the Living Room |

To use other names, set `voice_names` on the zone (comma-separated); it replaces that
zone's list. The zone names and Sonos room names stay as they are. Turn off
**Voice scripts** to remove the scripts again.

### Set up

1. In the Google Home app, link Spotify with the same account you use for the zones.
2. Pick each zone once in the Spotify app, so it is signed in to that account.
3. Make the scripts available to Google Home, in one of these ways:
   - **Home Assistant Matter Hub** add-on: add a bridge whose filter includes the pattern
     `script.mono_voice_*`, then pair that bridge in the Google Home app. Matter Hub is not
     a certified Matter product, so first create a project in the
     [Google Home Developer Console](https://console.home.google.com) with the same Google
     account, and add a Matter integration with vendor ID `0xFFF1` and product ID `0x8000`.
   - **Home Assistant Cloud** or the manual Google Assistant integration: expose the
     `mono_voice` scripts there.
4. To test without Google, start Spotify on any device and run one of the scripts from
   Settings > Automations & scenes > Scripts.

At startup the log lists every Google Cast device found on your network with its name and
model. `http://<HA IP>:8193/` shows the same list.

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
