# Kids Audio Machine 🎵

A simple, kid-friendly music player for a Raspberry Pi 4 with an 8" touchscreen
and a USB speaker. Big album-cover buttons, no menus to get lost in.

- **⭐ Favorites** — a left/right scrollable rail of the songs you've starred.
- **✨ Suggested** — a rail that surfaces familiar + fresh songs, refreshed daily.
- **🔍 Search** — a full-screen search with a big on-screen keyboard.
- **Now Playing** bar with play/pause, next/previous, a seek bar, and volume.
- **Auto-advance**: when a song ends, the next one in the rail plays automatically.

You supply the `.mp3` files. Album art is used if present; if not, the app
draws a colorful placeholder automatically.

---

## How it works (architecture)

Minimal moving parts, minimal bloat:

```
 ┌─────────────────────────────┐        ┌──────────────────────────┐
 │  Chromium (kiosk, fullscreen)│ <────> │  Flask web server         │
 │  - the touch UI              │  HTTP  │  (waitress, 1 process)    │
 │  - plays audio via <audio>   │        │  - scans your mp3 folder  │
 └─────────────────────────────┘        │  - reads tags (mutagen)   │
         │ audio out                     │  - extracts / makes art   │
         ▼                               │  - favorites + play counts│
   USB speaker                           └──────────────────────────┘
```

- The **browser plays the audio**, so playback stays perfectly in sync with the
  UI and goes straight out the Pi's default audio device (your USB speaker).
- The **server** just serves JSON, album images, and the mp3 bytes (with HTTP
  range support so the seek bar works).
- State is two small JSON files in `data/` — no database.

### Project layout

```
server/            Python backend
  config.py          paths + settings (all overridable via env vars)
  library.py         scans music folder, reads ID3 tags
  artwork.py         embedded art → sidecar image → generated placeholder
  store.py           favorites.json + playcounts.json (atomic writes)
  suggestions.py     picks the "Suggested" rail
  routes.py          the HTTP API
  __main__.py        `python -m server` → runs waitress
static/            the touch UI (index.html, style.css, app.js) — no frameworks
deploy/            Raspberry Pi install script + systemd services
scripts/           make_sample_music.py (test data generator)
tests/             automated tests (unittest)
music/             ← put your .mp3 files here (sub-folders OK)
data/              favorites, play counts, cached artwork (auto-created)
```

---

## Try it on your laptop first

```bash
./run-local.sh
# then open http://127.0.0.1:8080
```

No music yet? Generate 20 silent sample songs to click around with:

```bash
.venv/bin/python scripts/make_sample_music.py music
# restart run-local.sh (or POST /api/rescan)
```

To preview it from your phone on the same Wi-Fi:
`KAM_HOST=0.0.0.0 ./run-local.sh`, then browse to `http://<your-ip>:8080`.

---

## Adding your music and album art

1. Copy `.mp3` files into the `music/` folder. Sub-folders are fine and
   encouraged (e.g. `music/Artist/Album/01 - Song.mp3`).
2. Tell the app to pick up changes — either restart the server, tap nothing
   special, or run `curl -X POST localhost:8080/api/rescan`.

**Album art** is resolved in this order, per song:

1. **Embedded art** inside the mp3 (the standard ID3 "APIC" cover image).
2. A **sidecar image** in the same folder: `cover.jpg`, `folder.jpg`,
   `front.png`, etc. Drop one image in an album folder and every song in it
   uses that cover.
3. A **generated placeholder** — a colorful tile with the song's initial and a
   little music note. Nothing to do; this just happens when there's no art.

So you never *need* artwork, but you can add it any time by embedding it or by
dropping a `cover.jpg` next to the songs.

### Titles & names
Song/artist/album come from the mp3's tags. If a file has no title tag, the
filename is used (a leading track number like `03 - ` is stripped).

### Setting favorites
Tap the **♥** in the corner of any song tile (or the heart in the Now Playing
bar). Starred songs appear in the **Favorites** rail. Tap again to remove.

---

## Install on the Raspberry Pi (boots straight into the app)

Flash Raspberry Pi OS (Bookworm) and get the Pi on your network. Then:

```bash
# on the Pi
git clone <this-repo> ~/kids-audio-machine     # or copy the folder over
cd ~/kids-audio-machine
./deploy/install.sh
```

The installer:
- installs **chromium**, **cage** (a tiny single-app kiosk compositor — no full
  desktop required), **pipewire** (audio), and fonts;
- creates the Python venv and installs dependencies;
- installs and enables two systemd services:
  - `kids-audio-server` — the web server, and
  - `kids-audio-kiosk` — Chromium fullscreen via cage, started after the server.

Then finish two steps it prints:

```bash
# 1. add your music, then:
sudo systemctl restart kids-audio-server

# 2. choose the USB speaker as the audio output:
./deploy/set-audio-output.sh

# start the screen now (also auto-starts on every boot):
sudo systemctl start kids-audio-kiosk
```

### Already running the Pi OS **Desktop**? Simpler alternative
If you prefer the full desktop image, you can skip `cage`. Autostart Chromium
in kiosk mode instead:

```bash
mkdir -p ~/.config/autostart
cat > ~/.config/autostart/kids-audio.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Kids Audio
Exec=/home/pi/kids-audio-machine/deploy/kiosk-launch.sh
X-GNOME-Autostart-enabled=true
EOF
```
…and still enable the server service:
`sudo systemctl enable --now kids-audio-server`.

---

## Configuration (environment variables)

| Variable            | Default            | Meaning                                  |
|---------------------|--------------------|------------------------------------------|
| `KAM_MUSIC_DIR`     | `./music`          | Folder scanned for `.mp3` files          |
| `KAM_DATA_DIR`      | `./data`           | Favorites, play counts, art cache        |
| `KAM_HOST`          | `127.0.0.1`        | Bind address (`0.0.0.0` for LAN access)  |
| `KAM_PORT`          | `8080`             | Port                                     |
| `KAM_SUGGESTED_COUNT`| `24`              | Tiles in the Suggested rail              |
| `KAM_SEARCH_LIMIT`  | `60`               | Max search results                       |
| `KAM_ART_SIZE`      | `320`              | Default album image size (px)            |

On the Pi these live in `deploy/kids-audio-server.service`. To keep music on a
USB stick, point `KAM_MUSIC_DIR` at its mount path and restart the service.

---

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Covers library scanning, tag parsing, favorites, suggestions, search, all three
artwork paths (embedded / sidecar / placeholder), audio streaming with HTTP
range requests, play recording, and the served page — all against a throwaway
music/data folder, no network.

---

## Troubleshooting

- **No sound** → run `./deploy/set-audio-output.sh` and confirm a `*` sits next
  to your USB speaker in `wpctl status`. On an ALSA-only setup, use
  `deploy/asound.conf.example` instead.
- **Songs don't appear** → check they're under `KAM_MUSIC_DIR`, then
  `curl -X POST localhost:8080/api/rescan`. Watch logs with
  `journalctl -u kids-audio-server -f`.
- **Blank screen on boot** → the kiosk waits up to 60s for the server. Check
  `journalctl -u kids-audio-kiosk -f` and `systemctl status kids-audio-server`.
- **Wrong/ugly cover** → embed proper art in the mp3, or drop a `cover.jpg` in
  the album folder; delete the `data/art/` cache to force a rebuild.
```
