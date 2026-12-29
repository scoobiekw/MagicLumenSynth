"use strict";
let CFG = null, STATE = null, structure = "";
const WINDOW = new URLSearchParams(location.search).get("window") || "main";    // which window's panes this page shows
const $ = id => document.getElementById(id);
// Writes that skip an unchanged value: render redraws every poll, and the same text, title or
// hidden written again is still a DOM mutation, ~1,100 a poll on a big patch (#580).
function setText(el, text) { if (el.textContent !== text) el.textContent = text; }
function setTitle(el, title) { if (el.title !== title) el.title = title; }
function setHidden(el, hidden) { if (el.hidden !== hidden) el.hidden = hidden; }

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  return r.json();
}
// The box picked, sent one at a time: the app takes "none" at once and a box when it has a moment, so
// side by side a click on the background could overtake the click on a box just before it
let selecting = Promise.resolve();
const selectBox = what => selecting = selecting.catch(() => {}).then(() => api("/api/select", what));
const send = (address, ...args) => api("/api/control", {address, args});

const choiceLabel = c => CFG.choice_labels[c] || c.replace(/_/g, " ");     // the host's label, if it has one
// A float's text box steps by this on its arrows and the wheel; anything in range can be typed.
// (step "any" steps by 1, so from 0 they reached only whole numbers: #279.) A whole float steps
// by 1, a log one by a 1, 2 or 5 near a tenth of its low end, any other by one near a hundredth
// of its range.
function boxStep(p) {
  if (p.whole) return 1;
  const [lo, hi] = p.range;
  const near = p.curve === "log" ? Math.abs(lo) / 10 : (hi - lo) / 100;
  if (!(near > 0)) return "any";
  const ten = 10 ** Math.floor(Math.log10(near));
  return +([5, 2, 1].map(k => k * ten).find(s => s <= near * 1.0001)).toPrecision(6);
}
// A rate per bar slower than one a bar, as bars to one: 0.25 turns/bar is "4 bars/turn" (#279).
function slowRate(v, unit) {
  const a = Math.abs(v), m = /^(.+?)s?\/bar$/.exec(unit || "");
  return a > 1e-9 && a < 1 ? `= ${+(1 / a).toFixed(2)} bars/${m ? m[1] : "turn"}` : "";
}
function fmt(v) {
  if (typeof v !== "number") return String(v);
  const a = Math.abs(v);
  return a >= 1000 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : a >= 1 ? v.toFixed(2) : v.toFixed(3);
}

// ---------------------------------------------------------------- previews
function previewLoop(img, key) {            // an instance's static thumbnail, fetched when it is from a new frame
  let shown = -1, busy = false;
  return () => {
    const inst = STATE && (STATE.instances || []).find(i => i.id === key);
    if (busy || !inst || inst.thumb_frame < 0 || inst.thumb_frame === shown) return;
    busy = true;
    const want = inst.thumb_frame, next = new Image();
    next.onload = () => { img.src = next.src; shown = want; busy = false; };
    next.onerror = () => { busy = false; };
    next.src = `/api/preview/${encodeURIComponent(key)}.png?f=${want}`;
  };
}
let previewers = [];

