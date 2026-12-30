/* A pair of eyes: shown when nobody has touched the screen for a while, and while the voice assistant works. */
"use strict";

const FACE_AFTER_MS = 60 * 1000;     // no touch for this long
const SCREEN_OFF_MS = 5 * 60 * 1000 + 1000;  // just after KAM_SCREEN_OFF_MINUTES, so a tap wakes to the songs
const FACE_LINGER_MS = 1200;         // after the assistant finishes
const FACE_GIVE_UP_MS = 45 * 1000;   // in case the end of a request never arrives
const face = $("face");
let mood = "idle";
const openedAt = Date.now();
let moodTimer = null;

function resting() {
  const quiet = Date.now() - Math.max(lastTouch, openedAt);
  return quiet >= FACE_AFTER_MS && quiet < SCREEN_OFF_MS;
}

function look(x, y) {
  face.style.setProperty("--x", x);
  face.style.setProperty("--y", y);
}

function blink() {
  face.classList.add("blink");
  setTimeout(() => face.classList.remove("blink"), 130);
}

function settleFace() {
  face.hidden = mood === "idle" && !resting();
}

// mood: "listening", "processing", "responding" or "idle", as Home Assistant names them
function setMood(next) {
  clearTimeout(moodTimer);
  if (next === "idle") {
    moodTimer = setTimeout(() => {
      mood = face.dataset.mood = "idle";
      look(0, 0);
      settleFace();
    }, FACE_LINGER_MS);
    return;
  }
  mood = face.dataset.mood = next;
  look(0, next === "processing" ? -0.8 : 0);
  face.hidden = false;
  moodTimer = setTimeout(() => setMood("idle"), FACE_GIVE_UP_MS);
}

function liveliness() {
  if (!face.hidden) {
    const chance = Math.random();
    if (mood === "processing") look(Math.random() < 0.5 ? -0.7 : 0.7, -0.8);
    else if (mood === "idle" && chance < 0.45) look(Math.random() * 1.6 - 0.8, Math.random() - 0.5);
    else if (mood === "idle" && chance < 0.6) look(0, 0);
    if (chance > 0.4) blink();
    if (chance > 0.9) setTimeout(blink, 280);
  }
  setTimeout(liveliness, mood === "processing" ? 900 : 1800 + Math.random() * 3000);
}

if (document.documentElement.classList.contains("kiosk")) {
  // On click, not on touch, so that the tap does not reach the songs underneath.
  face.addEventListener("click", () => {
    clearTimeout(moodTimer);
    mood = face.dataset.mood = "idle";
    settleFace();
  });
  setInterval(settleFace, 2000);
  liveliness();
}
