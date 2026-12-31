// ---------------------------------------------------------------- a Media's transport bar
// In place of its loose Playing, Play, Pause, Stop, Restart and Scrub rows (#904): the buttons, the
// one in force lit (media_host.py's report: state, held, slow_backwards), and the file's length as a
// bar with the play head and the in and out points on it, to drag. The times under it are the
// Media's Measurements, so nothing more is sent to the page for them.
const MEDIA_BUTTONS = [      // [Trigger, state it is lit in, name, what it does, icon]
  ["restart", null, "To start", "Play from the start: the in point, or the out point when it plays backwards", "M3 3h2v10H3zM13 3v10L6 8z"],
  ["play_backwards", "backwards", "Play backwards", "Play backwards: Speed keeps its size and turns negative", "M12 3v10L4 8z"],
  ["pause", "pause", "Pause", "Pause here", "M4 3h3v10H4zM9 3h3v10H9z"],
  ["play_forwards", "forwards", "Play forwards", "Play forwards: Speed keeps its size and turns positive", "M4 3v10l8-5z"],
  ["stop", "stop", "Stop", "Pause at the start: the in point, or the out point when it plays backwards", "M4 4h8v8H4z"],
];
const MEDIA_HELD = {stop: "Off air: waiting at its start", pause: "Off air: holding its place"};
function mediaTime(seconds) {              // 75.25 -> "1:15.2" (cut, not rounded: 59.99 isn't "0:60.0")
  const tenths = Math.floor(Math.max(0, seconds) * 10 + 1e-6);
  return `${Math.floor(tenths / 600)}:${String(Math.floor(tenths / 10) % 60).padStart(2, "0")}.${tenths % 10}`;
}
// {el, rows: {parameter id: its update, for each the bar stands for}, update(inst, its Measurements, rowEls)}
function mediaBar(inst) {
  const make = (tag, className, more) => Object.assign(document.createElement(tag), {className, ...more});
  const param = id => inst.params.find(p => p.id === id);
  const el = make("div", "media-bar"), buttons = {}, rows = {play: () => {}};
  const row = make("div", "media-buttons");
  for (const [id, state, name, tip, icon] of MEDIA_BUTTONS) {
    const b = make("button", "", {type: "button"});
    b.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${icon}"/></svg><span class="slow"></span>`;
    b.setAttribute("aria-label", name);
    b.onclick = () => send(paramAddress(inst.id, id), 1);
    b.addEventListener("contextmenu", e => controlMenu(e, inst, param(id)));
    buttons[id] = {b, state, tip: `${tip}\n${paramAddress(inst.id, id)}`};
    rows[id] = () => {};
    const cell = make("div", "media-button");             // its MIDI learn button under it
    cell.append(b, midiLearn(paramAddress(inst.id, id)));
    row.append(cell);
  }
  row.append(midiLearn(paramAddress(inst.id, "playing"), null, "MIDI play/pause"));     // one pad for both
  // Playing's own row shows only while it has a modulator, to see it and switch it off. Its menu is
  // on the button row too, beside the buttons (a button's own menu has been opened by then)
  const [playing, playingUpdate] = control(inst, param("playing"));
  for (const on of [playing, row])
    on.addEventListener("contextmenu", e => { if (!e.defaultPrevented) controlMenu(e, inst, param("playing")); });
  rows.playing = q => { setHidden(playing, !q.mod); playingUpdate(q); };
  // The bar is Scrub's own row, with this track for its slider: its modulator, Range and MIDI stay
  const [scrub, scrubUpdate] = control(inst, param("scrub"));
  scrub.addEventListener("contextmenu", e => controlMenu(e, inst, param("scrub")));
  scrub.classList.add("learnable", "media-scrub");
  const track = make("div", "media-track"), part = make("span", "part");
  track.append(part);
  scrub.querySelector("input[type=range]").replaceWith(track);
  scrub.append(midiLearn(paramAddress(inst.id, "scrub")));
  const at = {in_point: 0, out_point: 1, progress: 0};      // where they are drawn, 0..1
  let dragging = null, draggedTo = 0, sentAt = 0, follows = false, scrubbed = null;
  const span = () => [Math.min(at.in_point, at.out_point), Math.max(at.in_point, at.out_point)];
  const heads = {};
  const place = (e, x) => { const v = `${(x * 100).toFixed(2)}%`; if (e.style.left !== v) e.style.left = v; };
  const draw = () => {
    const [lo, hi] = span(), head = lo + at.progress * (hi - lo);
    place(part, lo);
    const width = `${((hi - lo) * 100).toFixed(2)}%`;
    if (part.style.width !== width) part.style.width = width;
    for (const [id, x] of [["in_point", at.in_point], ["out_point", at.out_point], ["progress", head]]) {
      place(heads[id], x);
      const now = String(Math.round(x * 100));
      if (heads[id].getAttribute("aria-valuenow") !== now) heads[id].setAttribute("aria-valuenow", now);
    }
  };
  const moveTo = (id, x) => {               // x: 0..1 along the file
    x = Math.min(1, Math.max(0, x));
    sentAt = performance.now();
    if (id !== "progress") { at[id] = x; send(paramAddress(inst.id, id), x); return draw(); }
    const [lo, hi] = span();
    if (follows || hi <= lo) return;
    at.progress = Math.min(1, Math.max(0, (x - lo) / (hi - lo)));
    // Scrub jumps when its value changes, so the same place clicked again goes a hair beside it
    let value = at.progress;
    if (value === scrubbed) value += value < 0.5 ? 1e-6 : -1e-6;
    scrubbed = value;
    send(paramAddress(inst.id, "scrub"), value);
    draw();
  };
  for (const [id, name] of [["in_point", "In point"], ["out_point", "Out point"], ["progress", "Play head"]]) {
    const h = heads[id] = make("span", id === "progress" ? "head" : `point ${id}`, {tabIndex: 0, title: name});
    h.setAttribute("role", "slider"); h.setAttribute("aria-label", name);
    h.setAttribute("aria-valuemin", "0"); h.setAttribute("aria-valuemax", "100");
    h.onkeydown = e => {
      const step = {ArrowLeft: -0.01, ArrowDown: -0.01, ArrowRight: 0.01, ArrowUp: 0.01}[e.key];
      if (!step) return;
      e.preventDefault(); e.stopPropagation();
      const [lo, hi] = span();
      moveTo(id, (id === "progress" ? lo + at.progress * (hi - lo) : at[id]) + step);
    };
    if (id !== "progress") h.ondblclick = () => send(paramAddress(inst.id, id), param(id).default);
    track.append(h);
  }
  const along = e => { const r = track.getBoundingClientRect(); return (e.clientX - r.left) / r.width; };
  track.onpointerdown = e => {
    if (e.button) return;
    dragging = e.target === heads.in_point ? "in_point" : e.target === heads.out_point ? "out_point" : "progress";
    track.setPointerCapture(e.pointerId);
    draggedTo = e.clientX;
    if (dragging === "progress") moveTo("progress", along(e));       // a point moves once it is dragged
  };
  track.onpointermove = e => {              // not one in place: it would undo the hair's jump above
    if (!dragging || e.clientX === draggedTo) return;
    draggedTo = e.clientX;
    moveTo(dragging, along(e));
  };
  track.onpointerup = track.onpointercancel = track.onlostpointercapture = () => { dragging = null; };
  const times = make("div", "media-times", {title: "At the current speed, from the in point to the out point"});
  const [played, remaining, total] = ["Played", "Remaining", "Total"].map(name => {
    const v = make("b", ""), s = make("span", "");
    s.append(name + " ", v);
    times.append(s);
    return v;
  });
  const note = make("div", "media-note", {hidden: true});
  el.append(row, playing, scrub, times, note);
  rows.scrub = q => { scrubUpdate(q); scrubbed = q.value; };
  const update = (now, measures, rowEls) => {
    const m = now.media || {}, value = id => now.params.find(p => p.id === id);
    follows = !!value("follow").value;
    const [slowest, fastest] = value("speed").range;
    for (const [id, {b, state, tip}] of Object.entries(buttons)) {
      const lit = !!state && m.state === state, slow = id === "play_backwards" && !!m.slow_backwards;
      const no = follows ? "It follows the show's Transport, which plays and places it (Follow is on)"
        : (id === "play_backwards" && slowest >= 0) || (id === "play_forwards" && fastest <= 0)
          ? "Speed's Range in this patch (Min/Max) has no speed that way" : "";
      b.classList.toggle("on", lit);
      if (b.getAttribute("aria-pressed") !== String(lit) && state) b.setAttribute("aria-pressed", String(lit));
      if (b.disabled !== !!no) b.disabled = !!no;
      setText(b.querySelector(".slow"), slow ? "slow" : "");
      setTitle(b, no || (slow ? "This file (H.264, H.265 or alike) plays backwards slowly: Motion JPEG, DXV, HAP and ProRes don't\n" : "") + tip);
    }
    for (const id of ["off_air", "then_play"]) if (rowEls[id]) setHidden(rowEls[id], follows || m.kind === "audio");    // they don't apply
    const t = Object.fromEntries(measures.map(x => [x.name.slice(x.name.lastIndexOf("/") + 1), x.value]));
    setText(played, mediaTime((t.total || 0) - (t.remaining || 0)));
    setText(remaining, mediaTime(t.remaining || 0));
    setText(total, mediaTime(t.total || 0));
    setHidden(note, !m.held);
    setText(note, MEDIA_HELD[m.held] || "");
    if (dragging || performance.now() - sentAt < 300) return;        // a state from before the last move
    Object.assign(at, {in_point: value("in_point").value, out_point: value("out_point").value, progress: t.progress || 0});
    draw();
  };
  return {el, rows, update};
}
