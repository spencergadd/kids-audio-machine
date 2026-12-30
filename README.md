# Kids Audio Machine 🎵

A simple, kid-friendly music player for a Raspberry Pi 4 with a 7" 800x480
touchscreen and a USB, wired or Bluetooth speaker (larger screens such as 1280x800 work too).
Big album-cover buttons, no menus to get lost in.

- **Home** — every song as a big cover, or grouped with the **🎵 Songs**, **🎤 Artists**,
  **💿 Albums** and **🎧 Playlists** buttons at the top.
- **🎧 Playlists** — tapping one starts it. Tap **+** on a song to put it in a
  playlist or take it out.
- **⭐ Favorites** — off by default; see [Favorites](#favorites).
- **🔍 Search** — a full-screen search with a big on-screen keyboard.
- **Now Playing** bar with play/pause, next/previous, a seek bar, and volume.
- **👀 Eyes**: after a minute without a touch, the Pi's screen shows blinking eyes until it is tapped.
  Music keeps playing. They close when the screen turns off, so the tap that wakes it shows the music.
  They also react when a voice assistant reports what it is doing (`face`, under
  [Remote control](#remote-control)).
- **Auto-advance**: when a song ends, the next one on the screen plays automatically.
- **Off button** — hold for 3 seconds to turn the Pi off safely, or Bluetooth off or on.
- **For parents** — manage playlists at `/parents`, play through
  a [Bluetooth speaker](#bluetooth-speaker), use it as a [Spotify speaker](#spotify)
  (not tested with real playback yet), or control it from
  [Home Assistant](#remote-control).

You supply the music (`.mp3`, `.flac`, `.m4a`, `.ogg` or `.opus`). Album art is used if present; if not, the app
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
  UI and goes straight out the Pi's default audio device (USB, wired or Bluetooth).
- The **server** just serves JSON, album images, and the mp3 bytes (with HTTP
  range support so the seek bar works).
- State is a few small JSON files in `data/` — no database.

### Where the server runs

Either everything runs on the Pi, or the server runs next to your music library
on another machine and the Pi is only the screen and speaker. In the second
setup, favorites and play counts live on the server. If the network drops, the
player says so, then resumes the song when the connection returns.

### Project layout

```
server/            Python backend
  config.py          paths + settings (all overridable via env vars)
  library.py         scans music folder, reads ID3 tags
  artwork.py         embedded art → sidecar image → generated placeholder
  store.py           favorites, playlists, settings + play counts as JSON (atomic writes)
  remote.py          passes remote commands to the kiosk
  routes.py          the HTTP API
  __main__.py        `python -m server` → runs waitress
static/            the touch UI (index.html, style.css, app.js, face.js) — no frameworks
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

1. Copy music files into the `music/` folder. Sub-folders are fine and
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

### Hiding music from the kids' player
Put an empty file named `.nokids` in a folder to hide it and its subfolders.

### Titles & names
Song/artist/album come from the mp3's tags. If a file has no title tag, the
filename is used (a leading track number like `03 - ` is stripped).

### Playlists
Create, fill, rename and delete playlists from a phone or computer at
`http://<server>:8080/parents`. The player has no link to that page, and it has
no login.

### Favorites
Off by default, since very young kids don't need it. Turn it on under **Settings**
at `/parents`: every song gets a **♥** to tap, and a **Favorites** list appears under
Playlists. Turning it off keeps the list.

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
- installs and enables four systemd services:
  - `kids-audio-server` — the web server,
  - `kids-audio-kiosk` — Chromium fullscreen via cage, started after the server,
  - `kids-audio-screen` — turns the screen off when nobody is touching it. Music
    keeps playing, and the touch that wakes the screen does not press anything, and
  - `kids-audio-power` — lets the player turn the Pi off.

### Server on another machine

On a Debian machine that can see the music:

```bash
./deploy/install.sh --server
sudo nano /etc/default/kids-audio
```

```
KAM_HOST=0.0.0.0
KAM_MUSIC_DIR=/path/to/music
KAM_RESCAN_MINUTES=5
```

Restart it with `sudo systemctl restart kids-audio-server`. There is no login, so
keep it on your home network. Then, on the Pi:

```bash
./deploy/install.sh --screen http://SERVER:8080
```

### Finishing up on the Pi

```bash
# 1. add your music, then:
sudo systemctl restart kids-audio-server

# 2. choose the USB speaker as the audio output:
./deploy/set-audio-output.sh

# start the screen now (also auto-starts on every boot):
sudo systemctl start kids-audio-kiosk
```

### Turning the Pi or Bluetooth off
Hold the power button at the top right of the player for 3 seconds, then tap
**Power off**. Wait about 10 seconds before unplugging. To turn the Pi back on,
unplug it and plug it in again.

With a [Bluetooth speaker](#bluetooth-speaker) set up, the same screen has **Turn off
Bluetooth**. Sound then goes to the wired output. **Turn on
Bluetooth**, or a restart, reconnects the speaker.

The button shows only on the Pi's own screen. The page comes from the server,
which cannot turn these off, so it asks `deploy/power-helper.py` on the Pi. That
listens on `127.0.0.1:8090` only and accepts requests only from the player
(`KAM_URL`).

### Flipping the screen
If the Pi is mounted the other way up, run `./deploy/flip-screen.sh on` and restart.
It turns the picture, the touch and the startup text. `off` undoes it.

### Bluetooth speaker
Put the speaker in pairing mode (for an Amazon Echo, say "Alexa, pair"), then run
this on the Pi with part of the speaker's name:

```bash
./deploy/setup-bluetooth.sh echo
```

`kids-audio-bluetooth` keeps it connected, and sound goes to the wired output
while it is away. Pair within a few feet; walls shorten the range a lot.

If the music is choppy, put the Pi on 5 GHz Wi-Fi. Bluetooth shares the 2.4 GHz band.

If an Echo pairs but makes no sound, it may think the Pi is *its* speaker. Remove
"Kids Player" in the Alexa app and `bluetoothctl remove <address>` on the Pi, then
pair again. If it is still silent, unplug the Echo for 30 seconds.
`deploy/bluetooth-roles.lua` prevents this for new pairings.

### Spotify
The Pi can also be a speaker in the Spotify app, using
[Spotify Soloist](https://developer.spotify.com/documentation/soloist), Spotify's
own program for this. The kids' player and Spotify never play together: whichever
starts last pauses the other. (Playback itself is not tested yet.)

1. With a Spotify Premium account, create a Soloist API key at
   <https://developer.spotify.com/dashboard/soloist>.
2. On the Pi, run `./deploy/setup-spotify.sh` and paste the key when asked.
3. In the Spotify app on the same Wi-Fi, open the speaker list and pick
   **Kids Player**. Set `KAM_SPOTIFY_NAME` to change the name.

Each Soloist build stops working after 90 days, so a timer checks for a new one
every Sunday (`kids-audio-spotify-update.timer`). Soloist needs Debian 13's C
library; on Debian 12 the installer puts a private copy in `/opt/soloist/libc`
and leaves the system's own alone. The key and login are in `/var/lib/soloist`.

### Remote control
Another program, such as Home Assistant, can control the player on the Pi:

`POST /api/remote` with one command as JSON (`Content-Type: application/json`):

| Command | What it does |
|---|---|
| `{"action": "play"}` | Carry on with the current song |
| `{"action": "pause"}` | Pause |
| `{"action": "next"}` | Next song; stops after the last one |
| `{"action": "previous"}` | Back to the start of the song, or the one before if it just started |
| `{"action": "volume", "percent": 40}` | Set the player's volume, 0 to 100 |
| `{"action": "play_song", "id": "..."}` | Play one song, then stop |
| `{"action": "play_playlist", "id": "..."}` | Play a playlist from the start |
| `{"action": "face", "mood": "listening"}` | Show the eyes: `listening`, `processing`, `responding`, or `idle` when done |
| `{"action": "shuffle"}` | Play all songs in random order. With a playlist's `id`, only that playlist |

Song IDs come from `/api/songs` or `/api/search?q=...`, playlist IDs from
`/api/playlists`. The answer arrives once the player has done it: `{"ok": true}`
plus the state below. Otherwise it is `{"error": "..."}` with one of these codes:

| Code | Meaning |
|---|---|
| 400 | Not a valid command |
| 404 | Unknown song or playlist. Songs hidden with `.nokids` count as unknown |
| 409 | The player could not do it: no song loaded, nothing to play, or the song did not start |
| 503 | The player is not connected |
| 504 | The player did not answer within 5 seconds |

Commands are never saved for later.

`GET /api/remote/state`:

```json
{"connected": true, "state": "playing", "volume": 80,
 "song": {"id": "...", "title": "...", "artist": "...", "album": "...", "duration": 151.0,
          "is_favorite": false, "has_embedded_art": true, "art_url": "/api/art/...", "audio_url": "/api/audio/..."}}
```

`state` is `playing`, `paused` or `idle` (no song loaded). When `connected` is
`false`, the rest is `null`. The Pi counts as gone after 15 seconds without contact.

Only the page that the Pi's kiosk opens acts on commands, and only one at a time.
Set `KAM_KIOSK_IPS` on the server to the Pi's address so that no other device can
take that role. Spotify is not covered yet; `play`, `pause` and `volume` can be
passed on to it later without changing the commands.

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
| `KAM_MUSIC_DIR`     | `./music`          | Folder scanned for music                 |
| `KAM_DATA_DIR`      | `./data`           | Favorites, play counts, art cache        |
| `KAM_HOST`          | `127.0.0.1`        | Bind address (`0.0.0.0` for LAN access)  |
| `KAM_PORT`          | `8080`             | Port                                     |
| `KAM_RESCAN_MINUTES`| `0`                | Look for new music this often (0 = only at startup) |
| `KAM_URL`           | local server       | Server the screen connects to            |
| `KAM_SCREEN_OFF_MINUTES`| `5`          | Turn the touchscreen off after this long without a touch (0 = never). If you change it, change `SCREEN_OFF_MS` in `static/face.js` too |
| `KAM_SCREEN_FLIP`   | off                | Set by `deploy/flip-screen.sh`           |
| `KAM_SPOTIFY_NAME`  | `Kids Player`      | Name shown in the Spotify app            |
| `KAM_KIOSK_IPS`     | any                | Addresses that may act as the kiosk, separated by commas |
| `KAM_SEARCH_LIMIT`  | `60`               | Max search results                       |
| `KAM_ART_SIZE`      | `320`              | Default album image size (px)            |

Set these in `/etc/default/kids-audio`, then restart the services. To keep music
on a USB stick, point `KAM_MUSIC_DIR` at its mount path.

---

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Covers library scanning, tag parsing, favorites, playlists, search, all three
artwork paths (embedded / sidecar / placeholder), audio streaming with HTTP
range requests, play recording, remote control, the power button's helper, the
Spotify hand-off, and the served page — all against a throwaway
music/data folder, no network.

---

## Troubleshooting

- **No sound** → run `./deploy/set-audio-output.sh` and confirm a `*` sits next
  to your USB speaker in `wpctl status`. On an ALSA-only setup, use
  `deploy/asound.conf.example` instead.
- **Songs don't appear** → check they're under `KAM_MUSIC_DIR`, then
  `curl -X POST localhost:8080/api/rescan`. Watch logs with
  `journalctl -u kids-audio-server -f`.
- **Blank screen on boot** → check
  `journalctl -u kids-audio-kiosk -f` and `systemctl status kids-audio-server`.
- **Stuck on "Getting the music ready"** → the Pi can't reach the server. Check
  Wi-Fi and `KAM_URL` in `/etc/default/kids-audio`.
- **Remote control says "not connected"** → check that the Pi is on and the player
  is open, and that `KAM_KIOSK_IPS` on the server matches the Pi's address.
- **Not in the Spotify app** → the phone must be on the same Wi-Fi. Check
  `journalctl -u kids-audio-spotify -n 30`.
- **Wrong/ugly cover** → embed proper art in the mp3, or drop a `cover.jpg` in
  the album folder; delete the `data/art/` cache to force a rebuild.
```
