/* Kids Audio Machine — front-end logic (vanilla JS, no framework). */
"use strict";

const $ = (id) => document.getElementById(id);
async function getJson(url) {
  const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!r.ok) throw new Error(url + " " + r.status);
  return r.json();
}
const api = {
  favorites: () => getJson("/api/favorites"),
  songs: () => getJson("/api/songs"),
  search: (q) => getJson("/api/search?q=" + encodeURIComponent(q)),
  addFav: (id) => fetch("/api/favorites/" + id, { method: "POST" }),
  delFav: (id) => fetch("/api/favorites/" + id, { method: "DELETE" }),
  settings: () => getJson("/api/settings"),
  playlists: () => getJson("/api/playlists"),
  setInPlaylist: (pl, id, on) =>
    fetch("/api/playlists/" + pl + "/songs/" + id, { method: on ? "PUT" : "DELETE" }),
  played: (id) => fetch("/api/played/" + id, { method: "POST" }),
};

const audio = $("audio");

// Player state
let queue = [];         // array of track objects currently being played through
let queueIndex = -1;    // index of the current track in `queue`
let current = null;     // current track object

// Cached lists so we can re-render hearts after a favorite toggle
let favTracks = [];
let searchTracks = [];
let allTracks = [];       // every song
let showFavorites = false; // set on the parents' page
let playlists = [];       // each with its own tracks
let browseTracks = [];    // songs in the grid

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m + ":" + String(s).padStart(2, "0");
}

function artUrl(track, size) {
  return track.art_url + "?size=" + size;
}

// ---------------------------------------------------------------------------
// Tile rendering
// ---------------------------------------------------------------------------
function setHeart(heart, on) {
  heart.classList.toggle("on", on);
  heart.textContent = on ? "♥" : "♡";
}

function makeTile(track, context) {
  const tile = document.createElement("button");
  tile.className = "tile";
  tile.dataset.id = track.id;
  tile.dataset.context = context;

  const wrap = document.createElement("div");
  wrap.className = "tile-art-wrap";

  const img = document.createElement("img");
  img.className = "tile-art";
  img.loading = "lazy";
  img.alt = track.title;
  img.src = artUrl(track, 380);
  wrap.appendChild(img);

  const heart = document.createElement("button");
  heart.className = "tile-heart";
  setHeart(heart, track.is_favorite);
  heart.setAttribute("aria-label", "Favorite");
  heart.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleFavorite(track);
  });
  wrap.appendChild(heart);

  const add = document.createElement("button");
  add.className = "tile-add add-btn";
  add.textContent = "+";
  add.setAttribute("aria-label", "Add to a playlist");
  add.addEventListener("click", (e) => {
    e.stopPropagation();
    openPicker(track);
  });
  wrap.appendChild(add);

  const title = document.createElement("div");
  title.className = "tile-title";
  title.textContent = track.title;

  const artist = document.createElement("div");
  artist.className = "tile-artist";
  artist.textContent = track.artist;

  tile.append(wrap, title, artist);
  tile.addEventListener("click", () => playFromContext(track, context));

  if (current && current.id === track.id) tile.classList.add("playing");
  return tile;
}

function renderRail(el, tracks, context) {
  el.innerHTML = "";
  tracks.forEach((t) => el.appendChild(makeTile(t, context)));
}

// ---------------------------------------------------------------------------
// Loading data
// ---------------------------------------------------------------------------
const sameTracks = (a, b) => a.length === b.length && a.every((t, i) => t.id === b[i].id);

// ---------------------------------------------------------------------------
// Connection: reload when the server comes back, pick up new songs when idle
// ---------------------------------------------------------------------------
const REFRESH_MS = 5 * 60 * 1000;
const IDLE_MS = 60 * 1000;
let reconnecting = null;
let loaded = "";           // what the server last sent
let lastTouch = 0;
document.addEventListener("pointerdown", () => { lastTouch = Date.now(); }, true);

async function refresh() {
  const [songs, pls, favs, settings] =
    await Promise.all([api.songs(), api.playlists(), api.favorites(), api.settings()]);
  const next = JSON.stringify([songs, pls, favs, settings]);
  if (next === loaded) return;
  loaded = next;
  allTracks = songs;
  playlists = pls;
  favTracks = favs;
  showFavorites = settings.favorites;
  document.body.classList.toggle("no-favorites", !showFavorites);
  document.body.classList.toggle("no-playlists", !playlists.length);
  if (openPlaylist && findPlaylist(openPlaylist)) showPlaylist();
  else if (openPlaylist || !browseGroupOpen) keepScroll(() => showBrowse(browseView));
}

// Resolves once the server answers. Shows a banner while it doesn't.
function reconnect() {
  reconnecting ??= (async () => {
    for (;;) {
      try {
        await refresh();
        break;
      } catch (e) {
        $("offline").hidden = false;
        await new Promise((r) => setTimeout(r, 3000));
      }
    }
    $("offline").hidden = true;
    reconnecting = null;
  })();
  return reconnecting;
}

setInterval(() => {
  if (Date.now() - lastTouch > IDLE_MS) reconnect();
}, REFRESH_MS);

// ---------------------------------------------------------------------------
// Playback
// ---------------------------------------------------------------------------
function contextList(context) {
  if (context === "search") return searchTracks;
  if (context === "browse") return browseTracks;
  return [current].filter(Boolean);
}

function playFromContext(track, context) {
  const list = context === "group" ? [track] : contextList(context);
  const idx = list.findIndex((t) => t.id === track.id);
  queue = list.slice();
  queueIndex = idx >= 0 ? idx : 0;
  playTrack(queue[queueIndex]);
}

function playTrack(track) {
  if (!track) return;
  current = track;
  audio.src = track.audio_url;
  audio.play().catch(() => {});
  api.played(track.id).catch(() => {});
  updateNowPlaying();
  markPlayingTiles();
}

function playNext() {
  if (queueIndex < queue.length - 1) {
    queueIndex += 1;
    playTrack(queue[queueIndex]);
  } else {
    // End of the list: stop cleanly.
    audio.pause();
    $("npPlay").textContent = "▶";
  }
}

function playPrev() {
  // If more than 3s in, restart the current song first (like most players).
  if (audio.currentTime > 3 || queueIndex <= 0) {
    audio.currentTime = 0;
    return;
  }
  queueIndex -= 1;
  playTrack(queue[queueIndex]);
}

function togglePlay() {
  if (!current) return;
  if (audio.paused) audio.play().catch(() => {});
  else audio.pause();
}

// ---------------------------------------------------------------------------
// Now playing UI
// ---------------------------------------------------------------------------
function updateNowPlaying() {
  const np = $("nowPlaying");
  if (!current) {
    np.hidden = true;
    document.body.classList.add("no-np");
    closeNpScreen();
    return;
  }
  np.hidden = false;
  document.body.classList.remove("no-np");

  // Bottom bar
  $("npArt").src = artUrl(current, 200);
  $("npTitle").textContent = current.title;
  $("npArtist").textContent = current.artist;
  const favChar = current.is_favorite ? "♥" : "♡";
  const fav = $("npFav");
  fav.textContent = favChar;
  fav.classList.toggle("on", !!current.is_favorite);

  // Full-screen view
  $("npsArt").src = artUrl(current, 640);
  $("npsBackdrop").style.backgroundImage = "url('" + artUrl(current, 320) + "')";
  $("npsTitle").textContent = current.title;
  $("npsArtist").textContent = current.artist;
  const sFav = $("npsFav");
  sFav.textContent = favChar;
  sFav.classList.toggle("on", !!current.is_favorite);

  // "Up next" (because auto-advance is on)
  const next = queue[queueIndex + 1];
  const upnext = $("npsUpNext");
  if (next) {
    upnext.hidden = false;
    upnext.textContent = "Up next: " + next.title;
  } else {
    upnext.hidden = true;
  }
}

// ---------------------------------------------------------------------------
// Full-screen Now Playing: open / close
// ---------------------------------------------------------------------------
function openNpScreen() {
  if (!current) return;
  $("npScreen").hidden = false;
}
function closeNpScreen() {
  $("npScreen").hidden = true;
}

function markPlayingTiles() {
  document.querySelectorAll(".tile.playing").forEach((t) => t.classList.remove("playing"));
  if (!current) return;
  document.querySelectorAll('.tile[data-id="' + current.id + '"]')
    .forEach((t) => t.classList.add("playing"));
}

// ---------------------------------------------------------------------------
// Favorites
// ---------------------------------------------------------------------------
async function toggleFavorite(track) {
  const makeFav = !track.is_favorite;
  try {
    if (makeFav) await api.addFav(track.id);
    else await api.delFav(track.id);
  } catch (e) { /* ignore network hiccups */ }

  // Reflect the new state everywhere this track appears.
  [favTracks, searchTracks, allTracks, queue, ...playlists.map((p) => p.tracks)].forEach((list) => {
    const t = list.find((x) => x.id === track.id);
    if (t) t.is_favorite = makeFav;
  });
  if (current && current.id === track.id) current.is_favorite = makeFav;

  try { favTracks = await api.favorites(); } catch (e) { reconnect(); }
  if (openPlaylist === "favorites") showPlaylist();
  if (!$("searchOverlay").hidden) renderSearchResults(searchTracks);
  // Update in place, so the grid keeps its scroll position.
  document.querySelectorAll('#browseGrid .tile[data-id="' + track.id + '"] .tile-heart')
    .forEach((heart) => setHeart(heart, makeFav));
  updateNowPlaying();
  markPlayingTiles();
}

// ---------------------------------------------------------------------------
// Audio element events
// ---------------------------------------------------------------------------
function setPlayIcon(playing) {
  const ch = playing ? "⏸" : "▶";
  $("npPlay").textContent = ch;
  $("npsPlay").textContent = ch;
}

audio.addEventListener("ended", playNext);              // AUTO-ADVANCE
audio.addEventListener("error", async () => {
  const track = current;
  if (!track || !audio.error) return;
  const at = audio.currentTime;
  let online = true;
  try { await api.settings(); } catch (e) { online = false; }
  if (online) {                                         // the file is the problem
    if (current === track) playNext();
    return;
  }
  await reconnect();
  if (current !== track) return;
  audio.src = track.audio_url;                          // carry on where it stopped
  audio.currentTime = at;
  audio.play().catch(() => {});
});
audio.addEventListener("play", () => setPlayIcon(true));
audio.addEventListener("pause", () => setPlayIcon(false));
audio.addEventListener("timeupdate", () => {
  const dur = audio.duration || 0;
  const cur = fmtTime(audio.currentTime);
  const durTxt = fmtTime(dur);
  const pos = dur > 0 ? String(Math.round((audio.currentTime / dur) * 1000)) : "0";
  $("npCur").textContent = cur;
  $("npDur").textContent = durTxt;
  $("npsCur").textContent = cur;
  $("npsDur").textContent = durTxt;
  if (dur > 0 && !seeking) $("npSeek").value = pos;
  if (dur > 0 && !seekingScreen) $("npsSeek").value = pos;
});

// Bottom-bar controls
$("npPlay").addEventListener("click", togglePlay);
$("npNext").addEventListener("click", playNext);
$("npPrev").addEventListener("click", playPrev);
$("npFav").addEventListener("click", () => { if (current) toggleFavorite(current); });

// Full-screen controls (reuse the same handlers)
$("npsPlay").addEventListener("click", togglePlay);
$("npsNext").addEventListener("click", playNext);
$("npsPrev").addEventListener("click", playPrev);
$("npsFav").addEventListener("click", () => { if (current) toggleFavorite(current); });

// Open / close the full screen
$("npExpand").addEventListener("click", openNpScreen);
$("npArt").addEventListener("click", openNpScreen);
$("npMeta").addEventListener("click", openNpScreen);
$("npsClose").addEventListener("click", closeNpScreen);

// Seek — one flag per slider so they don't fight the timeupdate refresh
let seeking = false;
let seekingScreen = false;
function seekTo(fraction) {
  const dur = audio.duration || 0;
  if (dur > 0) audio.currentTime = fraction * dur;
}
$("npSeek").addEventListener("input", () => { seeking = true; });
$("npSeek").addEventListener("change", () => {
  seekTo(parseInt($("npSeek").value, 10) / 1000);
  seeking = false;
});
$("npsSeek").addEventListener("input", () => { seekingScreen = true; });
$("npsSeek").addEventListener("change", () => {
  seekTo(parseInt($("npsSeek").value, 10) / 1000);
  seekingScreen = false;
});

// Volume — keep both sliders in sync
function setVolume(pct) {
  const v = Math.max(0, Math.min(100, pct));
  audio.volume = v / 100;
  $("npVol").value = String(v);
  $("npsVol").value = String(v);
}
$("npVol").addEventListener("input", () => setVolume(parseInt($("npVol").value, 10)));
$("npsVol").addEventListener("input", () => setVolume(parseInt($("npsVol").value, 10)));
setVolume(80);

// ---------------------------------------------------------------------------
// Home: every song, or grouped by artist, album or playlist
// ---------------------------------------------------------------------------
let browseView = "songs";
let browseGroupOpen = false;
let openPlaylist = null;  // the playlist showing, if any
let browseScroll = 0;     // where the group list was, for coming back to it
const byName = (a, b) => a.localeCompare(b, undefined, { numeric: true, ignorePunctuation: true });

function keepScroll(render) {
  const scroll = $("browseGrid").scrollTop;
  render();
  $("browseGrid").scrollTop = scroll;
}

function browseBack() {
  showBrowse(browseView);
  $("browseGrid").scrollTop = browseScroll;
}

function showSongs(tracks) {
  browseTracks = tracks;
  renderRail($("browseGrid"), tracks, "browse");
  $("browseGrid").scrollTop = 0;
}

function showBrowse(view) {
  browseView = view;
  browseGroupOpen = false;
  openPlaylist = null;
  $("browseBack").hidden = true;
  $("browseTabs").hidden = false;
  $("browseGroup").hidden = true;
  document.querySelectorAll(".browse-tab")
    .forEach((tab) => tab.classList.toggle("on", tab.dataset.view === view));
  if (view === "songs") {
    showSongs(allTracks.slice().sort((a, b) => byName(a.title, b.title)));
    return;
  }
  if (view === "playlists") {
    showPlaylists();
    return;
  }
  const groups = new Map();
  allTracks.forEach((t) => {
    const key = t[view].toLowerCase();
    if (!groups.has(key)) groups.set(key, { name: t[view], tracks: [] });
    groups.get(key).tracks.push(t);
  });
  const grid = $("browseGrid");
  grid.innerHTML = "";
  [...groups.values()].sort((a, b) => byName(a.name, b.name))
    .forEach((group) => grid.appendChild(makeGroupTile(group)));
  grid.scrollTop = 0;
}

function showGroup(name, tracks) {
  browseGroupOpen = true;
  $("browseBack").hidden = false;
  $("browseTabs").hidden = true;
  $("browseGroup").hidden = false;
  $("browseGroup").textContent = name;
  showSongs(tracks);
}

function makeGroupTile({ name, tracks }) {
  // One song: a normal tile, so a tap plays it.
  const tile = makeTile(tracks[0], "group");
  tile.querySelector(".tile-title").textContent = name;
  tile.querySelector(".tile-artist").textContent =
    tracks.length === 1 ? tracks[0].title : tracks.length + " songs";
  if (tracks.length === 1) return tile;

  const group = tile.cloneNode(true);
  group.classList.add("group");
  group.classList.remove("playing");
  delete group.dataset.id;
  group.querySelectorAll(".tile-heart, .tile-add").forEach((b) => b.remove());
  group.addEventListener("click", () => {
    browseScroll = $("browseGrid").scrollTop;
    showGroup(name, tracks);
  });
  return group;
}

$("browseBack").addEventListener("click", browseBack);
document.querySelectorAll(".browse-tab")
  .forEach((tab) => tab.addEventListener("click", () => showBrowse(tab.dataset.view)));

// ---------------------------------------------------------------------------
// Playlists
// ---------------------------------------------------------------------------
function makePlaylistTile(pl) {
  const tile = document.createElement("button");
  tile.className = "tile playlist";
  const art = document.createElement("div");
  art.className = "tile-art-wrap";
  art.style.setProperty("--hue", parseInt(pl.id, 16) % 360);
  art.textContent = pl.emoji;
  const name = document.createElement("div");
  name.className = "tile-title";
  name.textContent = pl.name;
  tile.append(art, name);
  return tile;
}

const favoritesList = () => ({ id: "favorites", emoji: "⭐", name: "Favorites", tracks: favTracks });
const findPlaylist = (id) =>
  id === "favorites" ? showFavorites && favoritesList() : playlists.find((p) => p.id === id);

function showGridMessage(text) {
  const message = document.createElement("div");
  message.className = "search-empty";
  message.textContent = text;
  $("browseGrid").replaceChildren(message);
}

function showPlaylists() {
  const lists = showFavorites ? [favoritesList(), ...playlists] : playlists;
  $("browseGrid").replaceChildren(...lists.map((pl) => {
    const tile = makePlaylistTile(pl);
    tile.addEventListener("click", () => playPlaylist(pl.id));
    return tile;
  }));
  $("browseGrid").scrollTop = 0;
  if (!lists.length) showGridMessage("No playlists yet 🎧");
}

function playPlaylist(id) {
  const pl = findPlaylist(id);
  if (!pl) return;
  browseScroll = $("browseGrid").scrollTop;
  openPlaylist = id;
  showPlaylist();
  $("browseGrid").scrollTop = 0;
  if (pl.tracks.length) playFromContext(pl.tracks[0], "browse");
}

function showPlaylist() {
  const pl = findPlaylist(openPlaylist);
  if (!pl) return;
  keepScroll(() => showGroup(pl.emoji + " " + pl.name, pl.tracks));
  if (!pl.tracks.length) {
    showGridMessage("Tap " + (pl.id === "favorites" ? "♡" : "+") + " on any song to put it here 🎶");
  }
}

let pickerTrack = null;

function openPicker(track) {
  pickerTrack = track;
  $("pickerArt").src = artUrl(track, 200);
  $("pickerTitle").textContent = track.title;
  $("pickerGrid").replaceChildren(...playlists.map((pl) => {
    const tile = makePlaylistTile(pl);
    const showTick = () => tile.classList.toggle("ticked", pl.tracks.some((t) => t.id === track.id));
    tile.addEventListener("click", async () => {
      const add = !pl.tracks.some((t) => t.id === track.id);
      tile.disabled = true;
      try {
        const r = await api.setInPlaylist(pl.id, track.id, add);
        if (r.ok) pl.tracks = add ? [...pl.tracks, { ...track }] : pl.tracks.filter((t) => t.id !== track.id);
      } catch (e) {
        reconnect();
      }
      tile.disabled = false;
      showTick();
    });
    showTick();
    return tile;
  }));
  $("picker").hidden = false;
}

function closePicker() {
  $("picker").hidden = true;
  if (openPlaylist) showPlaylist();
}

$("pickerClose").addEventListener("click", closePicker);
$("npsAdd").addEventListener("click", () => { if (current) openPicker(current); });

// ---------------------------------------------------------------------------
// Search overlay + on-screen keyboard
// ---------------------------------------------------------------------------
let searchQuery = "";
let searchTimer = null;

function openSearch() {
  $("searchOverlay").hidden = false;
  searchQuery = "";
  $("searchInput").value = "";
  renderSearchResults([]);
}
function closeSearch() { $("searchOverlay").hidden = true; }

function runSearch() {
  $("searchInput").value = searchQuery;
  clearTimeout(searchTimer);
  const q = searchQuery.trim();
  if (!q) { renderSearchResults([]); return; }
  searchTimer = setTimeout(async () => {
    try {
      searchTracks = await api.search(q);
      renderSearchResults(searchTracks);
    } catch (e) {
      reconnect();
    }
  }, 180);
}

function renderSearchResults(tracks) {
  const box = $("searchResults");
  box.innerHTML = "";
  if (!searchQuery.trim()) {
    box.innerHTML = '<div class="search-empty">Tap letters below to find a song 🎶</div>';
    return;
  }
  if (tracks.length === 0) {
    box.innerHTML = '<div class="search-empty">No songs found. Try another word.</div>';
    return;
  }
  tracks.forEach((t) => box.appendChild(makeTile(t, "search")));
}

function kbPress(key) {
  if (key === "BACK") searchQuery = searchQuery.slice(0, -1);
  else if (key === "SPACE") searchQuery += " ";
  else if (key === "CLEAR") searchQuery = "";
  else searchQuery += key;
  runSearch();
}

function buildKeyboard() {
  const rows = ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"];
  const kb = $("keyboard");
  rows.forEach((row) => {
    const r = document.createElement("div");
    r.className = "kb-row";
    row.split("").forEach((ch) => {
      const k = document.createElement("button");
      k.className = "key";
      k.textContent = ch;
      k.addEventListener("click", () => kbPress(ch.toLowerCase()));
      r.appendChild(k);
    });
    kb.appendChild(r);
  });
  // Bottom row: space + backspace + clear
  const bottom = document.createElement("div");
  bottom.className = "kb-row";
  const space = document.createElement("button");
  space.className = "key space";
  space.textContent = "space";
  space.addEventListener("click", () => kbPress("SPACE"));
  const back = document.createElement("button");
  back.className = "key wide action";
  back.textContent = "⌫";
  back.addEventListener("click", () => kbPress("BACK"));
  const clr = document.createElement("button");
  clr.className = "key wide";
  clr.textContent = "clear";
  clr.addEventListener("click", () => kbPress("CLEAR"));
  bottom.append(clr, space, back);
  kb.appendChild(bottom);
}

$("searchOpen").addEventListener("click", openSearch);
$("searchClose").addEventListener("click", closeSearch);
$("searchClear").addEventListener("click", () => kbPress("CLEAR"));
// Also accept a real hardware keyboard if one is attached.
$("searchInput").removeAttribute("readonly");
$("searchInput").addEventListener("input", (e) => {
  searchQuery = e.target.value;
  runSearch();
});

// ---------------------------------------------------------------------------
// Power and Bluetooth: hold the button, then choose. deploy/power-helper.py does the rest.
// ---------------------------------------------------------------------------
const POWER_HOLD_MS = 3000;     // matches .power.holding in style.css
const POWER_ASK_MS = 15000;
const HELPER = "http://127.0.0.1:8090";
let powerTimer = null;

function holdPower(e) {
  e.preventDefault();
  clearTimeout(powerTimer);
  $("powerHold").classList.add("holding");
  powerTimer = setTimeout(() => {
    releasePower();
    $("powerAsk").hidden = false;
    loadBluetooth();
    powerTimer = setTimeout(closePowerAsk, POWER_ASK_MS);
  }, POWER_HOLD_MS);
}
function releasePower() {
  if (!$("powerHold").classList.contains("holding")) return;
  clearTimeout(powerTimer);
  $("powerHold").classList.remove("holding");
}
function closePowerAsk() {
  clearTimeout(powerTimer);
  $("powerAsk").hidden = true;
}

let bluetooth = null;           // "on", "off", or null when there is no speaker

async function askHelper(path, options) {
  const r = await fetch(HELPER + path, { cache: "no-store", signal: AbortSignal.timeout(20000), ...options });
  if (!r.ok) throw new Error("helper " + r.status);
  return (await r.json()).bluetooth;
}
async function loadBluetooth() {
  const button = $("powerBluetooth");
  button.hidden = true;
  try { bluetooth = await askHelper("/bluetooth"); } catch (e) { bluetooth = null; }
  button.disabled = false;
  button.textContent = bluetooth === "on" ? "Turn off Bluetooth" : "Turn on Bluetooth";
  button.hidden = !bluetooth;
}
async function switchBluetooth() {
  const button = $("powerBluetooth");
  button.disabled = true;
  button.textContent = "One moment…";
  clearTimeout(powerTimer);
  try {
    await askHelper("/bluetooth/" + (bluetooth === "on" ? "off" : "on"), { method: "POST" });
    closePowerAsk();
  } catch (e) {
    button.textContent = "That didn't work";
    powerTimer = setTimeout(closePowerAsk, 3000);
  }
}

$("powerBluetooth").addEventListener("click", switchBluetooth);
$("powerHold").addEventListener("pointerdown", holdPower);
["pointerup", "pointercancel", "pointerleave"]
  .forEach((type) => $("powerHold").addEventListener(type, releasePower));
$("powerHold").addEventListener("contextmenu", (e) => e.preventDefault());
$("powerNo").addEventListener("click", closePowerAsk);

// ---------------------------------------------------------------------------
// Remote control, on the kiosk only. See "Remote control" in the README.
// ---------------------------------------------------------------------------
const START_MS = 4000;          // shorter than ANSWER_SECONDS in server/remote.py
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let kioskOrder = 0;

function kioskPost(path, extra) {
  kioskOrder = Math.max(kioskOrder + 1, Date.now());
  const body = {
    kiosk: sessionStorage.kiosk,
    order: kioskOrder,
    state: {
      playing: !!current && !audio.paused,
      song_id: current ? current.id : null,
      volume: Math.round(audio.volume * 100),
    },
    ...extra,
  };
  return fetch("/api/remote/kiosk/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(14000),
  });
}

// Runs `start`, then resolves once sound is really playing.
async function startPlaying(start) {
  const playing = new Promise((resolve) => audio.addEventListener("playing", () => resolve(true), { once: true }));
  start();
  if (await Promise.race([playing, wait(START_MS)])) return;
  audio.pause();
  throw new Error("the song did not start");
}

async function runRemote(command) {
  if (command.action === "play_tracks") {
    queue = command.tracks;
    queueIndex = 0;
    await startPlaying(() => playTrack(queue[0]));
  } else if (command.action === "volume") {
    setVolume(command.percent);
  } else if (command.action === "pause") {
    audio.pause();
  } else if (command.action === "face") {
    setMood(command.mood);
  } else if (!current) {
    throw new Error("no song is loaded");
  } else if (command.action === "play") {
    if (audio.paused) await startPlaying(() => audio.play().catch(() => {}));
  } else if (command.action === "next") {
    playNext();
  } else if (command.action === "previous") {
    playPrev();
  }
}

async function remoteLoop() {
  sessionStorage.kiosk ??= Date.now() + "-" + Math.random();
  let timer = null;
  ["play", "pause", "volumechange", "loadstart"].forEach((type) => audio.addEventListener(type, () => {
    clearTimeout(timer);
    timer = setTimeout(() => kioskPost("state").catch(() => {}), 200);
  }));
  for (;;) {
    try {
      const r = await kioskPost("poll");
      if (!r.ok) throw new Error("refused");
      const { command } = await r.json();
      if (!command) continue;
      const result = { command_id: command.command_id, ok: true };
      try {
        await runRemote(command);
      } catch (e) {
        Object.assign(result, { ok: false, error: e.message });
      }
      await kioskPost("state", { result });
    } catch (e) {
      await wait(3000);
    }
  }
}
if (document.documentElement.classList.contains("kiosk")) remoteLoop();

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
async function init() {
  buildKeyboard();
  updateNowPlaying();              // hides the bar until something plays
  await reconnect();
}
init();
