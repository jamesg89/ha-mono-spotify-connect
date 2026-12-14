# Mono Spotify Connect for Sonos S1 (Home Assistant add-on repository)

Contains one add-on, [`mono_spotify_connect`](mono_spotify_connect/DOCS.md): Spotify Connect
devices per zone, forced mono, played on Sonos S1 (Gen 1) players.

## Install

Settings > Apps (Add-ons) > Store > ⋮ > Repositories, add
`https://github.com/jamesg89/ha-mono-spotify-connect`, then install "Mono Spotify Connect for Sonos".

The image is built by GitHub Actions on every push to `main` and published to
`ghcr.io/jamesg89/mono-spotify-connect`, so Home Assistant downloads it instead of compiling.
Bump `version` in `mono_spotify_connect/config.yaml` for each release.
