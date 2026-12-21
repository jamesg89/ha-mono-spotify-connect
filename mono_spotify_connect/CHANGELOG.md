# Changelog

## 0.1.2
- Default stream port is now 8193, because Music Assistant already uses 8097.
- Clear log message when the stream port is taken, instead of a traceback.
- librespot picks a free Spotify Connect discovery port itself, instead of fixed ports 5800-5803.
- Speaker names match ignoring case, spaces and punctuation ("SONOS Livingroom" finds "SONOS Living Room"). Default Living Room name fixed.
- Faster starts: Sonos players are found once at startup, and a missing name triggers a new 5-second search at most once a minute (Whole Home took ~15 s to start before).
- When a zone takes speakers from Whole Home, the speakers it leaves behind now leave the group and go quiet instead of playing silence.
- Log lines show when Spotify starts a zone and how long the Sonos start took.

## 0.1.1
- Default speaker names match the Sonos rooms: SONOS Kitchen, SONOS Bed & Bath, SONOS Livingroom.
- Zones skip speakers that are not found instead of failing.
- Image is prebuilt on GitHub (ghcr.io/jamesg89/mono-spotify-connect) so Home Assistant downloads it instead of compiling.

## 0.1.0
- First version: four Spotify Connect devices, mono MP3 downmix, Sonos S1 grouping and playback, volume sync.
