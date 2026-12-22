ARG BUILD_FROM=ghcr.io/home-assistant/base-python:3.13-alpine3.24

# ---- Stage 1: build librespot (Spotify Connect receiver) -------------------
FROM rust:1-alpine AS librespot
ARG LIBRESPOT_VERSION=0.8.0
RUN apk add --no-cache musl-dev gcc g++ make cmake perl pkgconf patch
# No audio backends: we only use the built-in "pipe" backend (raw PCM to stdout).
# The patch lets the add-on tell a running librespot to take over playback (voice control).
COPY librespot-voice.patch /tmp/
RUN wget -qO- "https://static.crates.io/crates/librespot/librespot-${LIBRESPOT_VERSION}.crate" | tar xz -C /tmp \
 && cd "/tmp/librespot-${LIBRESPOT_VERSION}" \
 && patch -p1 < /tmp/librespot-voice.patch \
 && cargo install --path . --locked \
      --no-default-features --features "rustls-tls-webpki-roots,with-libmdns" \
 && strip /usr/local/cargo/bin/librespot

# ---- Stage 2: the add-on ----------------------------------------------------
FROM ${BUILD_FROM}
RUN apk add --no-cache ffmpeg
COPY app/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY --from=librespot /usr/local/cargo/bin/librespot /usr/bin/librespot
COPY app/ /app/
COPY run.sh /run.sh
RUN chmod a+x /run.sh /app/onevent.py
CMD ["/run.sh"]

LABEL \
    org.opencontainers.image.title="Home Assistant App: Mono Spotify Connect for Sonos" \
    org.opencontainers.image.description="Spotify Connect zones, forced mono, played on Sonos S1 players." \
    org.opencontainers.image.source="https://github.com/jamesg89/ha-mono-spotify-connect"
