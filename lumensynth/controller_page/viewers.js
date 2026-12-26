// ------------------------------------------------------------ the Viewer pop-out (scoobiekw/MagicLumenSynth#767): live
// JPEG pictures over /viewers (controller_feed.py has the messages), only while it is open and the page is seen;
// each tile's source and the rate are this tablet's own (localStorage)
const $ = id => document.getElementById(id);
const CODE = new URLSearchParams(location.search).get("k") || "";
const SEAT = new URLSearchParams(location.search).get("host");     // a window on this computer (base.js): it takes no tablet's place
const SELECTED = "@selected", STORE = "lumen.viewers", DEFAULTS = ["side_a", "side_b", SELECTED];
const STALE = 3000;                 // ms with no picture before a tile dims
let saved = {};
try { saved = JSON.parse(localStorage.getItem(STORE) || "{}") || {}; } catch (e) { saved = {}; }
const pick = Array.isArray(saved.tiles) && saved.tiles.length === 3 ? saved.tiles.map(String) : DEFAULTS.slice();
let fps = [4, 8, 12, 15].includes(saved.fps) ? saved.fps : 8;
const bigAt = Number.isInteger(saved.big) && saved.big >= -1 && saved.big < 3 ? saved.big : -1;
let place = Array.isArray(saved.place) && saved.place.length === 2 && saved.place.every(v => v >= 0 && v <= 1) ? saved.place : null;   // where three side by side was dragged to
let open = false, big = bigAt, lastBig = big >= 0 ? big : 0, vws = null, backoff = 250, retry = 0, pingTimer = 0, heard = 0, paired = true;
let sources = [], selected = null;
const pane = $("viewers"), btn = $("vbtn");
function store() { try { localStorage.setItem(STORE, JSON.stringify({tiles: pick, fps, big, place})); } catch (e) { /* private mode */ } }
const tiles = pick.map((_, i) => {
  const el = document.createElement("div"); el.className = "vtile stale";
  const canvas = document.createElement("canvas"), sel = document.createElement("select");
  el.append(canvas, sel); $("vtiles").append(el);
  canvas.addEventListener("click", () => setBig(big === i ? -1 : i));
  sel.addEventListener("change", () => { pick[i] = sel.value; store(); fillPick(); tell(); });
  const b = document.createElement("button"); b.type = "button"; b.addEventListener("click", () => setBig(i)); $("vpick").append(b);
  return {el, canvas, sel, b, ctx: canvas.getContext("2d"), at: 0, seq: 0};
});
function setBig(i) {
  const shrinks = open && big >= 0 && i < 0;
  big = i; if (i >= 0) lastBig = i; store(); layoutTiles();
  if (shrinks) { pane.style.display = "none"; void pane.offsetWidth; pane.style.display = ""; }     // drawn afresh: nothing of the large one stays
}
$("vthree").addEventListener("click", () => setBig(-1));
$("vone").addEventListener("click", () => setBig(lastBig));
function fillPick() { tiles.forEach((t, i) => { t.b.textContent = label(pick[i]); }); }
function label(id) {
  if (id === SELECTED) return selected ? `Selected: ${selected[1]}` : "Selected";
  const s = sources.find(s => s[0] === id); return s ? s[1] : `${id} (not in the patch)`;
}
function fillSelects() {
  tiles.forEach((t, i) => {
    const ids = [SELECTED, ...sources.map(s => s[0])];
    if (!ids.includes(pick[i])) ids.push(pick[i]);
    t.sel.replaceChildren(...ids.map(id => { const o = document.createElement("option"); o.value = id; o.textContent = label(id); return o; }));
    t.sel.value = pick[i];
  });
  fillPick();
}
function sizeOf(t) {                // the canvas's pixels: the tile's size, at most 1.5 x (venue Wi-Fi)
  const k = Math.min(window.devicePixelRatio || 1, 1.5), w = Math.max(16, Math.round(t.canvas.clientWidth * k));
  return [w, Math.round(w * 9 / 16)];
}
function tell() {
  if (!vws || vws.readyState !== 1) return;
  const show = {};
  tiles.forEach((t, i) => { if (big < 0 || big === i) { const s = sizeOf(t); const o = show[pick[i]];
    show[pick[i]] = o ? [Math.max(o[0], s[0]), Math.max(o[1], s[1])] : s; } });
  vws.send(JSON.stringify({show, fps}));
}
// The layout's popouts open over the viewer: it stands above the whole layout, so it has a hole where each is, which
// shows it and lets touches through
let holing = 0;
function holes() {
  if (!holing) holing = requestAnimationFrame(() => { holing = 0; cut(); });
}
function cut() {
  const v = pane.getBoundingClientRect(), w = v.width, h = v.height, out = [];
  if (open) for (const el of document.querySelectorAll("#stage .n.pop")) {
    const r = el.getBoundingClientRect();
    const [x0, y0, x1, y1] = [Math.max(0, r.left - v.left), Math.max(0, r.top - v.top), Math.min(w, r.right - v.left), Math.min(h, r.bottom - v.top)];
    if (r.width && x0 < x1 && y0 < y1) out.push(`M${x0} ${y0}H${x1}V${y1}H${x0}Z`);
  }
  pane.style.clipPath = out.length ? `path(evenodd, "M0 0H${w}V${h}H0Z ${out.join(" ")}")` : "";
}
document.addEventListener("popout", holes);
new ResizeObserver(holes).observe(pane);
function layoutTiles() {
  pane.classList.toggle("big", big >= 0);
  $("vthree").classList.toggle("on", big < 0); $("vone").classList.toggle("on", big >= 0);
  tiles.forEach((t, i) => { t.el.classList.toggle("big", big === i); t.b.classList.toggle("on", big === i); });
  requestAnimationFrame(() => { for (const t of tiles) { const [w, h] = sizeOf(t); if (t.canvas.width !== w) { t.canvas.width = w; t.canvas.height = h; } } tell(); });
}
function draw(id, bitmap) {
  for (const t of tiles) {
    if (pick[tiles.indexOf(t)] !== id) continue;
    const c = t.canvas, k = Math.min(c.width / bitmap.width, c.height / bitmap.height);
    const w = bitmap.width * k, h = bitmap.height * k;
    t.ctx.fillStyle = "#000"; t.ctx.fillRect(0, 0, c.width, c.height);
    t.ctx.drawImage(bitmap, (c.width - w) / 2, (c.height - h) / 2, w, h);
    t.at = performance.now(); t.el.classList.remove("stale");
  }
  bitmap.close();
}
const decoding = new Map();         // source id -> the newest frame asked to decode (an older one finishing later is dropped)
function picture(buf) {
  const v = new DataView(buf), n = v.getUint32(12, true), frame = v.getUint32(8, true);
  const id = new TextDecoder().decode(new Uint8Array(buf, 16, n));
  decoding.set(id, frame);
  createImageBitmap(new Blob([new Uint8Array(buf, 16 + n)], {type: "image/jpeg"}))      // decoded off the main thread
    .then(b => { if (decoding.get(id) === frame && open) draw(id, b); else b.close(); }, () => {});
}
function wanted() { return open && paired && document.visibilityState === "visible"; }
function connect() {
  clearTimeout(retry);
  if (!wanted() || (vws && vws.readyState <= 1)) return;
  vws = new WebSocket(`ws://${location.host}/viewers?k=${encodeURIComponent(CODE)}${SEAT ? `&host=${encodeURIComponent(SEAT)}` : ""}`);
  vws.binaryType = "arraybuffer";
  const me = vws;
  me.onopen = () => {
    backoff = 250; heard = performance.now(); tell();
    clearInterval(pingTimer);
    pingTimer = setInterval(() => { if (me.readyState !== 1) return;
      if (performance.now() - heard > 6000) { me.close(); return; }       // Wi-Fi gone unseen: start again
      me.send(JSON.stringify({ping: performance.now()}));
      for (const t of tiles) t.el.classList.toggle("stale", performance.now() - t.at > STALE); }, 2000);
  };
  me.onmessage = e => {
    heard = performance.now();
    if (typeof e.data !== "string") { picture(e.data); return; }
    const m = JSON.parse(e.data);
    if (m.sources) { sources = m.sources; selected = m.selected; fillSelects(); }
  };
  me.onclose = e => {
    if (me !== vws) return;
    clearInterval(pingTimer); vws = null;
    if (e.code === 4001) { paired = false; return; }
    if (!wanted()) return;
    retry = setTimeout(connect, backoff * (0.75 + Math.random() / 2));
    backoff = Math.min(backoff * 2, 4000);
  };
}
function disconnect() {
  clearTimeout(retry); clearInterval(pingTimer);
  if (vws) { const w = vws; vws = null; w.close(); }
}
function follow() { if (wanted()) connect(); else disconnect(); }
function setOpen(on) {
  open = on; pane.classList.toggle("open", on); btn.classList.toggle("open", on);
  if (on) { fillSelects(); layoutTiles(); }
  follow();
}
// three side by side dragged by its bar, off whatever it covers: kept as a share of the screen's room each way
// (the stylesheet's --vx, --vy), so a turned or smaller screen still shows all of it. Two taps put it back
const DRAG = 6, TAPS = 350;         // px before a press is a drag; ms between the two taps
let grab = null, tapped = -TAPS;
function putPane() {
  pane.classList.toggle("moved", !!place);
  if (place) { pane.style.setProperty("--vx", place[0]); pane.style.setProperty("--vy", place[1]); }
  holes();
}
function room() {                   // where its corner is at the start and the end of its room, as the stylesheet has it
  const at = v => { place = [v, v]; putPane(); const r = pane.getBoundingClientRect(); return [r.left, r.top]; };
  const was = place, ends = [at(0), at(1)];
  place = was; putPane();
  return ends;
}
$("vhead").addEventListener("pointerdown", e => {
  if (grab || big >= 0 || e.target.closest("button,select")) return;
  const r = pane.getBoundingClientRect();
  grab = {id: e.pointerId, x: e.clientX, y: e.clientY, left: r.left, top: r.top, ends: null};
  try { $("vhead").setPointerCapture(e.pointerId); } catch (err) { /* gone already */ }
  e.preventDefault();
});
$("vhead").addEventListener("pointermove", e => {
  if (!grab || e.pointerId !== grab.id) return;
  const by = [e.clientX - grab.x, e.clientY - grab.y];
  if (!grab.ends) {
    if (Math.hypot(...by) < DRAG) return;
    grab.ends = room(); pane.classList.add("moving");
  }
  const [from, to] = grab.ends;
  place = [grab.left, grab.top].map((v, i) => to[i] > from[i] ? Math.max(0, Math.min(1, (v + by[i] - from[i]) / (to[i] - from[i]))) : 0);
  putPane();
});
function letGo(e) {
  if (!grab || e.pointerId !== grab.id) return;
  const dragged = !!grab.ends, now = performance.now();
  grab = null; pane.classList.remove("moving");
  if (!dragged && e.type === "pointerup" && now - tapped < TAPS) { place = null; putPane(); tapped = -TAPS; }
  else tapped = dragged ? -TAPS : now;
  store();
}
for (const kind of ["pointerup", "pointercancel", "lostpointercapture"]) $("vhead").addEventListener(kind, letGo);
putPane();
btn.addEventListener("click", () => setOpen(!open));
$("vclose").addEventListener("click", () => setOpen(false));
$("vfps").value = String(fps);
$("vfps").addEventListener("change", e => { fps = +e.target.value; store(); tell(); });
document.addEventListener("visibilitychange", () => { backoff = 250; follow(); });
window.addEventListener("online", () => { backoff = 250; follow(); });
window.addEventListener("resize", () => { if (open) layoutTiles(); holes(); });
window.__lumen = window.__lumen || {};
window.__lumen.viewers = {setOpen, setBig, get big() { return big; }, get socket() { return vws; }, pick, get sources() { return sources; }};
