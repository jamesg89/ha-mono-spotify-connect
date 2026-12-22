# Changelog

## 0.2.1
- Fix: the voice scripts were never created, because the add-on didn't see its Home Assistant access token. The log now says so if the token is missing.
- Documentation: registering Matter Hub with Google before pairing.

## 0.2.0
- Voice control: start Spotify on a Google speaker, then turn on a zone by name ("turn on Kitchen Sonos") to move the music there in mono. The add-on creates one Home Assistant script per spoken name. See the documentation for the Google Home setup.
- Each zone has several spoken names (whole home / whole house, bedroom / bathroom, "Sonos in the kitchen"). Zone and Sonos names are unchanged. `voice_names` on a zone replaces them.
- Google speakers on the network are listed in the log at startup and on the status page.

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
