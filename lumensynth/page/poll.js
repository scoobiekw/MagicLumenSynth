// A box selected in the node graph (in any window: App.select) scrolls this window's Parameters
// pane, if it shows it, so that instance's parameters are at the top.
let selectionSeen = null;
function followSelection(sel) {
  if (!sel) return;
  if (selectionSeen !== null && sel.n !== selectionSeen && sel.instance) tiles.reveal(sel.instance);
  selectionSeen = sel.n;
}

// The header's Blackout badge (#433): while every Output is at black, or fading to or from it.
// View > MIDI input, OSC input and DMX input (#580, #596): the switches are the host's (settings.py's inputs.json),
// so every window shows them; off, a badge in the header says so, and a click turns it back on.
let inputsHeld = 0;                     // as uiHeld: a poll from before the switch can't undo it
function inputBadges(sw) {
  if (!sw || performance.now() < inputsHeld) return;
  setHidden($("midiOffBadge"), sw.midi !== false);
  setHidden($("oscOffBadge"), sw.osc !== false);
  setHidden($("dmxOffBadge"), sw.dmx !== false);
}
async function switchInput(which, on) {
  const r = await api("/api/settings", {input_switches: {[which]: on}});
  if (!r || !r.ok) return menubar.dialog("That didn't work", (r && r.error) || "It didn't work.");
  inputsHeld = 0;
  inputBadges(r.input_switches);
  inputsHeld = performance.now() + 1000;
  menubar.refresh();
}
function blackoutBadge(b) {
  const badge = $("blackoutBadge");
  badge.hidden = !b || !(b.on || b.fading);
  if (badge.hidden) return;
  badge.classList.toggle("fading", b.fading);
  badge.title = b.on ? "Every Output is fading to or at black (Ctrl+Shift+B): click to bring them back"
    : "Every Output is fading back from black (Ctrl+Shift+B): click to fade to black again";
  badge.textContent = !b.fading ? "BLACKOUT"
    : `BLACKOUT ${b.on ? "fading out" : "fading back"} ${Math.round((1 - b.level) * 100)}%`;
}

// The state is kept between polls: the host sends what changed in it since this page's last one
// (page_state.py, scoobiekw/MagicLumenSynth#508: building all of it ten times a second held frames
// up). kept: {since (the token to ask with), parts {top-level key: value}, instances {id: entry},
// order [instance ids], thumbs {id: its thumb_frame, sent apart: a moving picture's change at every
// poll}}, null before the first; d: GET /api/state?since='s answer, everything when d.full. Returns
// what to keep, with the state as render takes it as its "state".
function stateFrom(kept, d) {
  if (!kept || d.full) kept = {parts: {}, instances: {}, order: [], thumbs: {}};
  const parts = Object.assign({}, kept.parts, d.parts), instances = Object.assign({}, kept.instances, d.instances);
  for (const k of d.gone) delete parts[k];
  const order = d.order || kept.order, thumbs = d.thumbs || kept.thumbs;
  for (const id of Object.keys(instances)) if (!order.includes(id)) delete instances[id];
  const whole = id => id in thumbs ? Object.assign({}, instances[id], {thumb_frame: thumbs[id]}) : instances[id];
  return {since: d.since, parts, instances, order, thumbs,
          state: Object.assign({}, parts, {instances: order.map(whole)})};
}

let polled = null;
let polledAt = 0;                       // when the poll shown was asked for: it may lack what was answered later
// What a page changes it shows at once, and a poll asked for before the host answered may still say how
// it was. So whatever shows its own changes sends them through one of these: tell(promise) while one is
// sent, and fresh(), whether the poll shown is newer than all their answers, so its word can be taken.
function hostWord() {
  let waiting = 0, answeredAt = 0;
  return {
    async tell(sent) {
      waiting++;
      try { return await sent; } finally { waiting--; answeredAt = performance.now(); }
    },
    fresh: () => !waiting && polledAt > answeredAt,
  };
}
async function poll() {
  const asked = performance.now();
  try {
    polled = stateFrom(polled, await api("/api/state?since=" + encodeURIComponent(polled ? polled.since : "")));
    polledAt = asked;
    render(polled.state);
  } catch (e) { /* the app is stopping */ }
  setTimeout(poll, 100);
}
setInterval(() => previewers.forEach(f => f()), 1000 / 30);

// The first-run note (first_run.py, scoobiekw/MagicLumenSynth#410): where the picture goes and
// where the TouchOSC layout is, in the main window until dismissed, which the host keeps; and the
// note that 0.4 spells its OSC addresses anew (address_note.py), with a button to the setting.
function launchNote(id, note, dismiss, ...more) {
  const b = $(id);
  b.textContent = "";
  if (!note || WINDOW !== "main") return;
  const ok = Object.assign(document.createElement("button"), {textContent: "Got it", title: "Don't show this again"});
  ok.onclick = async () => {
    const r = await api(dismiss, {}).catch(e => ({ok: false, error: String(e)}));
    if (r.ok) b.textContent = ""; else alert(r.error);
  };
  b.append(note.text, ...more, ok);
}

async function boot() {
  CFG = await api("/api/config");
  interfaceSize(CFG.interface);
  mouseNavigation(CFG.mouse);
  document.title = WINDOW === "main" ? CFG.title : `${CFG.title} - ${WINDOW.replace("window", "window ")}`;
  document.body.classList.toggle("pane-window", WINDOW !== "main");
  Object.assign($("stageWhite"), {min: CFG.stage_white_range[0], max: CFG.stage_white_range[1]});
  $("stageWhite").oninput = e => send(CFG.control.stage_white, Number(e.target.value));
  $("stageWhite").ondblclick = () => send(CFG.control.stage_white, CFG.stage_white_default);     // back to default
  for (let n = 1; n <= CFG.max_beats_per_bar; n++) $("beatsPerBar").append(new Option(n, n));
  $("beatsPerBar").onchange = e => send(CFG.control.beats_per_bar, Number(e.target.value));
  for (const [when, name] of Object.entries(CFG.quantizes)) $("globalQuantize").append(new Option(name, when));
  $("globalQuantize").onchange = e => send(CFG.control.quantize, e.target.value);
  $("tap").onclick = () => send(CFG.control.tap);
  $("clockOrder").onclick = () => menubar.settings("Clock sources");
  $("link").onchange = e => send(CFG.control.link, e.target.checked ? 1 : 0);
  $("restartOnBar").onchange = e => send(CFG.control.restart_on_bar, e.target.checked ? 1 : 0);
  $("tap").after(midiLearn(CFG.control.tap));
  keyBindings.set(CFG.keys);                          // until the menu brings it, kept fresh
  keyBindings.on("outputs_toggle", () => send(CFG.control.fullscreen_toggle));     // Resolume's key
  keyBindings.on("blackout", () => send(CFG.control.blackout));
  performKeys();
  keyBindings.start();                                // before menubar.start(): see its onKey
  $("blackoutBadge").onclick = () => send(CFG.control.blackout);
  $("midiOffBadge").onclick = () => switchInput("midi", true);
  $("oscOffBadge").onclick = () => switchInput("osc", true);
  $("dmxOffBadge").onclick = () => switchInput("dmx", true);
  $("stageWhiteDone").onclick = () => { $("stageWhitePop").hidden = true; };
  showMidiLearn();
  menubar.start();
  updates.start();
  launchNote("firstRun", CFG.first_run, "/api/first_run/dismiss");
  const old = Object.assign(document.createElement("button"), {textContent: "OSC address setting", title: "File > Settings > Connections"});
  old.onclick = () => menubar.settings("OSC addresses");
  launchNote("addressNote", CFG.address_note, "/api/address_note/dismiss", old);
  $("hostError").textContent = CFG.host_error || "";
  poll();
}
boot();
