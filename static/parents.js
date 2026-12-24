/* Parents' page: arrange the home screen; create, rename, fill and delete playlists. */
"use strict";

const $ = (id) => document.getElementById(id);
const ICONS = [..."🧹💃🎬🌙🚗🎉🎄🐶🦖👑🚀🌈🎸🛁🍎⚽"];
const ROW_NAMES = { playlists: "🎧 Playlists", favorites: "⭐ Favorites", suggested: "✨ Suggested" };
let layout = [];
let playlists = [];
let songs = [];
let editing = null;     // id of the playlist being renamed
let openList = null;    // id of the playlist whose songs are showing
let icon = ICONS[0];

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function call(method, path, body) {
  const r = await fetch("/api/" + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body && JSON.stringify(body),
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Something went wrong");
  return r.json();
}

// Run a change, then show the result (or the error).
async function run(change) {
  $("error").textContent = "";
  try {
    await change();
    [layout, playlists, songs] =
      await Promise.all(["layout", "playlists", "songs"].map((path) => call("GET", path)));
  } catch (e) {
    $("error").textContent = e.message;
  }
  render();
}

function saveLayout(change) {
  const rows = layout.map((row) => ({ ...row }));
  change(rows);
  run(() => call("PUT", "layout", rows));
}

function renderLayout() {
  const move = (i, by) => saveLayout((rows) => rows.splice(i + by, 0, ...rows.splice(i, 1)));
  $("rows").replaceChildren(...layout.map((row, i) => el("div", { className: "homerow" },
    el("label", {},
      el("input", { type: "checkbox", checked: row.show,
        onchange: (e) => { const show = e.target.checked; saveLayout((rows) => { rows[i].show = show; }); } }),
      ROW_NAMES[row.id]),
    el("button", { textContent: "↑", ariaLabel: "Move up", disabled: i === 0, onclick: () => move(i, -1) }),
    el("button", { textContent: "↓", ariaLabel: "Move down", disabled: i === layout.length - 1, onclick: () => move(i, 1) }))));
}

function render() {
  renderLayout();
  $("lists").replaceChildren(...playlists.map((pl) => {
    const card = el("div", { className: "card" },
      el("div", { className: "row" },
        el("span", { className: "big", textContent: pl.emoji }),
        el("div", { className: "name" }, pl.name,
          el("div", { className: "muted", textContent: pl.tracks.length + (pl.tracks.length === 1 ? " song" : " songs") })),
        el("button", { textContent: "Songs", onclick: () => { openList = openList === pl.id ? null : pl.id; render(); } }),
        el("button", { textContent: "Edit", onclick: () => edit(pl) }),
        el("button", { textContent: "Delete", className: "danger", onclick: () => {
          if (confirm(`Delete the playlist "${pl.name}"? The songs stay in the library.`)) {
            if (editing === pl.id) edit(null);
            run(() => call("DELETE", "playlists/" + pl.id));
          }
        } })));
    if (openList === pl.id) {
      const has = new Set(pl.tracks.map((t) => t.id));
      card.append(el("div", { className: "songs" }, ...songs.slice()
        .sort((a, b) => a.title.localeCompare(b.title))
        .map((t) => el("label", {},
          el("input", { type: "checkbox", checked: has.has(t.id),
            onchange: (e) => run(() => call(e.target.checked ? "PUT" : "DELETE", `playlists/${pl.id}/songs/${t.id}`)) }),
          el("span", {}, t.title, el("div", { className: "muted", textContent: t.artist }))))));
    }
    return card;
  }));
  $("icons").replaceChildren(...[...new Set([...ICONS, icon])].map((ch) => el("button", {
    type: "button", textContent: ch, className: ch === icon ? "on" : "",
    onclick: () => { icon = ch; render(); },
  })));
}

function edit(pl) {
  editing = pl && pl.id;
  icon = pl ? pl.emoji : ICONS[0];
  $("name").value = pl ? pl.name : "";
  $("formTitle").textContent = pl ? "Edit playlist" : "New playlist";
  $("save").textContent = pl ? "Save" : "Create";
  $("cancel").hidden = !pl;
  render();
  if (pl) $("form").scrollIntoView({ behavior: "smooth" });
}

$("cancel").onclick = () => edit(null);
$("form").onsubmit = (e) => {
  e.preventDefault();
  const body = { name: $("name").value, emoji: icon };
  run(async () => {
    await (editing ? call("PATCH", "playlists/" + editing, body) : call("POST", "playlists", body));
    edit(null);
  });
};
run(async () => {});
