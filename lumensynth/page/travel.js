// ---------------------------------------------------------------- Travel (#908)
// A float's Travel: the span inside its Range that live controls (MIDI, DMX, pads, TouchOSC, the web
// controller: whatever sends /norm) cover, set by two handles in a strip under its slider, as a clip's
// in and out points are. The slider itself keeps the whole Range, so it sends real units.

// 0..1 along a parameter's curve over its Range (p.range) <-> its units, as params.py's from_norm and to_norm
function curveReal(p, v) {
  const [lo, hi] = p.range;
  if (v <= 0) return lo;
  if (v >= 1) return hi;                    // exactly, where the sum can miss it by a rounding
  return p.curve === "log" ? lo * (hi / lo) ** v : lo + v * (hi - lo);
}
function curveNorm(p, x) {
  const [lo, hi] = p.range;
  return p.curve === "log" ? Math.log(x / lo) / Math.log(hi / lo) : (x - lo) / (hi - lo);
}

// Handles ({key: element}) dragged along `track`: move(key, 0..1 along it) for each step, done(key)
// as one is let go, reset(key) on a double-click. Returns held(): whether one is held or was moved
// within HANDLE_HOLD ms, when a state from before the last send can't move the handles back.
// The track is measured only while one is dragged. (The modulator's Window and the Travel.)
const HANDLE_HOLD = 500;
function dragHandles(track, handles, {move, reset, done = () => {}}) {
  let dragging = null, movedAt = -HANDLE_HOLD;
  for (const [k, h] of Object.entries(handles)) {
    h.onpointerdown = e => { dragging = k; h.setPointerCapture(e.pointerId); e.preventDefault(); };
    h.onpointermove = e => {
      if (dragging !== k) return;
      const r = track.getBoundingClientRect();
      movedAt = performance.now();
      move(k, Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1));
    };
    h.onpointerup = h.onpointercancel = h.onlostpointercapture = () => {
      if (dragging !== k) return;
      dragging = null; movedAt = performance.now();
      done(k);
    };
    h.ondblclick = () => { movedAt = performance.now(); reset(k); };
  }
  return () => dragging !== null || performance.now() - movedAt < HANDLE_HOLD;
}

// The strip under float p's `slider`, in its row: built once Min/Max is on or the patch sets a Travel
// (a big patch has some 800 of these rows, most with neither), dragged only with Min/Max on. Returns
// show(q), for each state q of the parameter; row.showTravel is the same with the last one, for the
// Min/Max button.
const TRAVEL_SEND = 50;                     // ms between a dragged handle's messages, at the least
function travelStrip(p, addr, row, slider) {
  let ui = null, last = null;
  const show = q => {
    if (q) last = q;
    if (!last) return;
    if (!ui) {
      if (!last.travel && !row.closest(".ranges")) return;
      if (slider.matches(":active")) return;    // being dragged: moving it in the page would end that; the next state does
      ui = travelHandles(p, addr, row, slider);
    }
    ui(last);
  };
  row.showTravel = () => show();
  return show;
}
// `at` with handle k ("from" or "to") dragged to v, all 0..1 along p's curve: never past the other one,
// and on whole numbers for a whole parameter.
function movedHandle(p, at, k, v) {
  const other = k === "from" ? at[1] : at[0], side = k === "from" ? -1 : 1;
  let stop = other + side * 0.01;
  if (p.whole) {
    v = curveNorm(p, Math.round(curveReal(p, v)));
    stop = curveNorm(p, Math.round(curveReal(p, other)) + side);
  }
  v = k === "from" ? Math.max(Math.min(v, stop), 0) : Math.min(Math.max(v, stop), 1);
  return k === "from" ? [v, other] : [other, v];
}
function travelHandles(p, addr, row, slider) {
  const make = className => Object.assign(document.createElement("span"), {className});
  const cell = make("travelcell"), strip = make("travel"), band = make("window");
  const handles = {from: make("handle from"), to: make("handle to")};
  const readout = make("unit travelnow");
  slider.replaceWith(cell);
  cell.append(slider, strip);
  strip.append(band, handles.from, handles.to);
  row.querySelector(":scope > .rangepanel").append(readout);
  let at = [0, 1], shown = "", timer = null, sentAt = -TRAVEL_SEND;       // at: both ends, 0..1 along the slider
  const place = () => {
    const [from, to] = at.map(v => curveReal(p, v)), all = at[0] <= 0 && at[1] >= 1;
    const now = `${at} ${from} ${to}`;
    if (now === shown) return;              // unchanged: no writes, so no relayout
    shown = now;
    band.style.left = handles.from.style.left = at[0] * 100 + "%";
    handles.to.style.left = at[1] * 100 + "%";
    band.style.width = (at[1] - at[0]) * 100 + "%";
    cell.classList.toggle("set", !all);
    readout.textContent = all ? "Travel: all" : `Travel ${fmt(from)} .. ${fmt(to)}`;
    strip.title = `Travel ${fmt(from)} .. ${fmt(to)}${p.unit ? " " + p.unit : ""}: what MIDI, DMX, pads, TouchOSC and the web controller cover.`
      + " The slider and typed values keep the whole range.\nWith Min/Max on, drag a handle; double-click it to put it back at its end";
  };
  const post = () => {
    clearTimeout(timer); timer = null; sentAt = performance.now();
    if (at[0] <= 0 && at[1] >= 1) send(addr + "/travel");
    else send(addr + "/travel", ...at.map(v => curveReal(p, v)));
  };
  const move = (k, v) => { at = movedHandle(p, at, k, v); place(); };
  const held = dragHandles(strip, handles, {
    move: (k, v) => {
      move(k, v);
      if (timer === null) timer = setTimeout(post, Math.max(0, TRAVEL_SEND - (performance.now() - sentAt)));
    },
    done: () => { if (timer !== null) post(); },
    reset: k => { at = k === "from" ? [0, at[1]] : [at[0], 1]; place(); post(); },
  });
  return q => {
    if (!held()) at = q.travel ? q.travel.map(v => Math.min(Math.max(curveNorm(p, v), 0), 1)) : [0, 1];
    place();
  };
}
