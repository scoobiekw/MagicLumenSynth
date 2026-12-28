// ---------------------------------------------------------------- clock
function renderClock(c) {
  $("bpm").textContent = c.bpm.toFixed(1);
  const bar = Math.floor(c.beat / c.beats_per_bar) + 1, beat = Math.floor(c.beat % c.beats_per_bar) + 1;
  $("clockBar").textContent = bar; $("beat").textContent = beat;
  $("pulse").classList.toggle("on", c.beat % 1 < 0.25);
  const lead = c.sources.find(x => x.id === c.leader);       // only the source that leads: their order is in Settings
  $("leader").textContent = lead ? clockName(lead) : c.leader;
  $("leaderDot").classList.toggle("alive", !!(lead && lead.alive));
  $("leaderBpm").textContent = lead && lead.bpm && lead.id !== "tap" ? `${lead.bpm.toFixed(1)}` : "";
  if (document.activeElement !== $("beatsPerBar")) $("beatsPerBar").value = c.beats_per_bar;
  if (document.activeElement !== $("globalQuantize")) $("globalQuantize").value = c.quantize;
  if (document.activeElement !== $("restartOnBar")) $("restartOnBar").checked = !!c.restart_on_bar;
  if (document.activeElement !== $("lagMs")) $("lagMs").value = c.lag.ms;
  $("lagNow").textContent = lagNow(c.lag);
}
// How far ahead of its source the clock is running now, in words: a minus would be read both ways
// (Pulse's Latency Compensation uses one for early).
function lagNow(lag) {
  if (!lag.compensated) return "not compensated";       // beside the leading source's name
  const ms = Math.round(lag.early_ms);
  return ms > 0 ? `${ms} ms early` : ms < 0 ? `${-ms} ms late` : "";
}
const clockName = s => (CFG.clock_names[s.id] || s.id) + (s.reach && s.reach !== s.id ? ` (${s.reach})` : "");

// File > Settings' tabs (scoobiekw/MagicLumenSynth#494): each section of the dialog is in one of them.
function settingsTabs() {
  return [{name: "Connections", sections: ["Ports", "OSC feedback goes to", "OSC addresses", "Clock sources", "Pulse"]},
          {name: "Rendering", sections: ["Frame rate", "Quality", "Thumbnails"]},
          {name: "Performing", sections: ["Blackout", "Keys"]},
          {name: "Files and memory", sections: ["Shaders folder", "History memory"]},
          {name: "TouchOSC", sections: ["Color palette", "Serve to TouchOSC"]},
          {name: "Web controller", sections: ["Web controller"]},
          {name: "Now playing page", sections: ["Now playing page"]}];
}
// The tab File > Settings opens at: the one holding `section` when that names one (a place that
// points at it: File > Settings > Clock sources), else `kept`, the one opened last, while it is
// still one, else the first.
function settingsTabAt(section, kept) {
  const tabs = settingsTabs();
  return (tabs.find(t => t.sections.includes(section)) || tabs.find(t => t.name === kept) || tabs[0]).name;
}

// File > Settings > Clock sources: which leads the master clock when several are there, in order
// (tap tempo always last), and each one's Lag compensation switch. A change applies at once; the
// order is kept in the patch, as the clock is, the switches in the settings folder.
function clockSources() {
  const ul = Object.assign(document.createElement("ul"), {className: "sources", id: "sources"});
  const draw = () => {
    const c = STATE && STATE.clock;
    ul.textContent = "";
    if (!c) return;
    const order = c.sources.map(s => s.id).filter(id => id !== "tap");
    c.sources.forEach((s, i) => {
      const li = document.createElement("li");
      if (s.id === c.leader) li.className = "leader";
      li.innerHTML = `<span class="dot${s.alive ? " alive" : ""}"></span><span class="name"></span><span class="bpm"></span>`;
      li.children[1].textContent = `${i + 1}. ${clockName(s)}${s.id === c.leader ? ": leads now" : ""}`;
      li.children[2].textContent = s.bpm ? s.bpm.toFixed(1) : "";
      const box = Object.assign(document.createElement("input"), {type: "checkbox", checked: s.compensate});
      box.dataset.source = s.id;
      const refresh = async () => {
        STATE = Object.assign({}, STATE, {clock: (await api("/api/state")).clock});
        draw();
      };
      box.onchange = async () => {
        await send(CFG.control.compensate.replace("{source}", s.id), box.checked ? 1 : 0);
        await refresh();
      };
      const compensate = Object.assign(document.createElement("label"), {title:
        "Run this source early by the Master clock pane's Lag compensation; off for a sender that already compensates"});
      compensate.append(box, "Compensate");
      li.append(compensate);
      for (const [label, d] of [["↑", -1], ["↓", 1]]) {
        const b = Object.assign(document.createElement("button"), {className: "small", textContent: label,
          title: d < 0 ? "Before the one above" : "After the one below", type: "button"});
        if (s.id === "tap") b.style.visibility = "hidden";   // Tap always comes last: this keeps its switch in line
        b.onclick = async () => {
          const o = order.slice(), j = i + d;
          if (j < 0 || j >= o.length) return;
          [o[i], o[j]] = [o[j], o[i]];
          await send(CFG.control.clock_priority, ...o);
          await refresh();
        };
        li.append(b);
      }
      ul.append(li);
    });
  };
  draw();
  const timer = setInterval(() => { if (ul.isConnected) draw(); else clearInterval(timer); }, 1000);   // alive, BPM, who leads
  return ul;
}

// Ableton Link: on or off, and how many Link apps are in its session.
function renderLink(l) {
  if (!l) return;
  if (document.activeElement !== $("link")) $("link").checked = l.enabled;
  $("linkPeers").textContent = l.error ? l.error : !l.enabled ? "" : l.peers === 1 ? "1 peer" : `${l.peers} peers`;
}

// ---------------------------------------------------------------- state
// An idle instance (nothing on air or watched reads it, so it doesn't run) shows its thumbnail dimmed.
// While an Output is on air the thumbnails don't update (state's thumbs_paused): each says so.
const THUMBS_PAUSED = "Thumbnail paused while an Output is on air (File > Settings > Thumbnails)";
const idleThumbs = new Map();               // instance id -> its tile's thumbnail, found once
function dimIdle(inst, paused) {
  let thumb = idleThumbs.get(inst.id);
  if (!thumb || !thumb.isConnected) {        // a selector over the whole page per instance per poll was ~35 ms
    thumb = document.querySelector(`.instance[data-id="${CSS.escape(inst.id)}"] .thumb`);
    if (thumb) idleThumbs.set(inst.id, thumb); else idleThumbs.delete(inst.id);
  }
  if (!thumb) return;
  thumb.classList.toggle("idle", !!inst.idle);
  const title = [inst.idle ? "Idle: not on air, not running" : "", paused ? THUMBS_PAUSED : ""].filter(Boolean).join(". ");
  if (thumb.title !== title) thumb.title = title;
}

// The programs holding a lot of the graphics card's memory (gpu_apps.py): in the main window until
// they are closed, or dismissed until the app starts again.
function gpuAppsNote(text) {
  const b = $("gpuApps");
  if (WINDOW !== "main" || (b.dataset.text || "") === (text || "")) return;
  b.dataset.text = b.textContent = text || "";
  if (!text) return;
  const ok = Object.assign(document.createElement("button"), {textContent: "Got it", title: "Hide this until the app starts again"});
  ok.onclick = () => api("/api/gpu_apps/dismiss", {});
  b.append(" ", ok);
}
// The host's tally (#396): "on_air" (red), "previewed" (green) or "idle", as classes on el.
const TALLY_WORDS = {on_air: "On air", previewed: "Previewed", idle: "Idle"};
function frameText(o) {                 // the frame an Output sends (services.py SendService.frame, #427)
  const f = o && o.frame;
  return f ? ` · ${f.size[0]}×${f.size[1]}` + (f.note ? `: ${f.note}` : "") : "";
}
function showTallyClass(el, inst) {
  el.classList.toggle("on-air", inst.tally === "on_air");
  el.classList.toggle("previewed", inst.tally === "previewed");
}
// On air, previewed or idle, Bypass, and a Take waiting for its point (#395, #396, #397).
function showTally(u, inst) {
  showTallyClass(u.box, inst);
  u.box.classList.toggle("bypassed", !!inst.bypassed);
  setText(u.tally, (TALLY_WORDS[inst.tally] || "Idle") + (inst.bypassed ? " · Bypassed" : ""));
  u.tally.classList.toggle("idle", inst.tally === "idle");
  setHidden(u.bypassNote, !inst.bypassed);
  if (u.bypassBtn) {
    u.bypassBtn.classList.toggle("on", !!inst.bypassed);
    setText(u.bypassBtn, inst.bypassed ? "Bypassed" : "Bypass");
  }
  for (const b of u.triggers) {               // found once, as the box was built
    const armed = (inst.pending || []).includes(b.dataset.trigger);
    b.classList.toggle("armed", armed);
    setText(b, armed ? `${b.dataset.label}: armed` : b.dataset.label);
    b.dataset.title ??= b.title;
    if (!armed) { setTitle(b, b.dataset.title); continue; }
    const q = inst.params.find(p => p.id === b.dataset.quantize);
    setTitle(b, `Waits to land ${CFG.choice_labels[q ? q.value : b.dataset.quantize] || ""}. Press again to call it off`);
  }
}

// What an instance's drawing reads besides its own entry: a change to any of these draws every
// instance again. The graph (its Group's name, a Router's wires), the fonts (a Countdown's list),
// every instance's name (a Router's inputs), and whether the app window's API is there yet (a
// Media's Browse buttons).
// The Measurements and DMX universes, which a Follower's live values change at every poll, are read
// only by a card's body (its Measurements, an open modulator's Source list): a change to them draws
// just the cards built and in the page.
function sharedParts(s) {
  return {graph: s.graph, fonts: s.fonts, names: s.instances.map(i => i.name).join("\n"),
          app: !!(window.pywebview && window.pywebview.api)};
}
// Whether two entries hold the same values, key by key (a thumbnail's frame aside: the thumbnail
// fetches its own). The host's unchanged parts are the very same objects from poll to poll.
function sameEntry(a, b) {
  if (a === b) return true;
  if (!a || !b) return false;
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  for (const k of ka) if (a[k] !== b[k] && k !== "thumb_frame") return false;
  return true;
}
const TOUCHED_MS = 2000;
let drawnWith = {};                     // the Measurements and DMX universes the built cards were last drawn with                // a card clicked or typed in is drawn every poll this long after
// An instance's card drawn from its entry: the header always, the body while it is built and in the page.
function drawInstance(inst, s, u, shared) {
  u.drawn = inst; u.shared = shared;
  const live = u.built && !u.parked;
  if (u.title.textContent !== inst.name) {            // renamed here or in the node graph
    u.title.textContent = inst.name; u.title.title = `${inst.name}: double-click to rename`;
  }
  u.short(inst);                                      // its short label (#581)
  const group = ((s.graph && s.graph.groups) || []).find(g => g.members.includes(inst.id));
  const groupName = group ? group.name : "";          // "Fringes · Pattern A": which of the same-named boxes (#403)
  if ((u.title.dataset.group || "") !== groupName) {
    if (groupName) u.title.dataset.group = groupName; else delete u.title.dataset.group;
  }
  const screen = inst.output && inst.output.screen;
  const pj = inst.output && inst.output.projector;        // a Mapping's projector window
  setText(u.err, inst.error || (inst.output && inst.output.error) || (screen && (screen.error || screen.warning))
    || (pj && (pj.error || pj.warning)) || (inst.combine && inst.combine.warning) || "");
  let sendsText = null;                // its sends line, written once below if it changed
  if (inst.receives_over) {
    const r = inst.source;
    const size = (r && r.size ? ` ${r.size[0]}×${r.size[1]}` : "")
      + (r && r.receiving && r.rate != null ? ` · ${r.rate} fps` : "")
      + (r && r.dropped ? ` · ${r.dropped} dropped` : "")
      + (r && r.via ? ` · ${r.via}` : "");
    sendsText = !r ? `${inst.receives_over}: not receiving`
      : r.resting ? `${inst.receives_over}: closed while idle (Keep Open is off)`
      : r.error ? `${inst.receives_over}: ${r.error}`
      : `${r.receiving ? "Receiving" : "Connected to"} ${inst.receives_over} "${r.source}"${size}`
        + (inst.ndi_ptz && inst.ndi_ptz.supported ? " · PTZ" : "")
        + (inst.ndi_ptz && inst.ndi_ptz.error ? ` · PTZ: ${inst.ndi_ptz.error}` : "")
        + (inst.ndi_ptz && inst.ndi_ptz.waiting && inst.ndi_ptz.waiting.length
           ? ` · set ${inst.ndi_ptz.waiting.join(" and ")} too: its position isn't known` : "")
        + (inst.ndi_ptz && inst.ndi_ptz.yields ? " · the PTZ module in its Group moves this camera: use its controls" : "");
    const any = inst.any_source || "any";       // an Audio In's: "settings"
    fillLists("sources", inst.id, JSON.stringify(inst.sources), () => [any, ...inst.sources].map(n => new Option(n)));
  }
  if (inst.ptz) {                     // a PTZ's camera (ptz.py): whether it answers, where it reads
    sendsText = inst.ptz.error || inst.ptz.status || "";
    if (live) for (const [id, row] of Object.entries(u.rowEls)) row.classList.toggle("unsupported", inst.ptz.unsupported.includes(id));
    if (live && u.ptz) u.ptz.update(inst.ptz);
  }
  if (inst.ndi_ptz && live) {         // NDI In's PTZ (ndi_ptz.py): its groups show only for a source that takes PTZ
    const p = inst.ndi_ptz;
    for (const id of p.params) {
      const row = u.rowEls[id];
      if (!row) continue;
      row.classList.toggle("unsupported", p.unsupported.includes(id));
      setHidden(row.closest(".group"), !p.supported);
    }
  }
  if (inst.media)                     // a Media's file (media_host.py): what it is, or why it won't play
    sendsText = inst.media.error || inst.media.status || "";
  if (inst.countdown)                 // a Countdown (countdown.py): what it counts to, or why it shows nothing
    sendsText = [inst.countdown.status, inst.countdown.error].filter(Boolean).join(" · ");
  if (inst.text_plus)                 // a TextPlus (text_plus.py): why it shows nothing, or not in its font
    sendsText = inst.text_plus.error || "";
  if (inst.names_font) {              // a Countdown's or TextPlus's fonts: the installed ones (fonts.py)
    const names = STATE.fonts || [];
    fillLists("fonts", inst.id, String(names.length), () => names.map(n => new Option(n)));
  }
  if (inst.full_screen) {
    sendsText = (screen && screen.showing ? `Full Screen on ${screen.display}` : "Full Screen: not showing")
      + frameText(inst.output);
    fillLists("displays", inst.id, JSON.stringify(inst.displays), () => inst.displays.map(d => new Option(d.label, d.name)));
  }
  if (inst.names_output) {          // a Viewer: the Outputs it can follow (#401)
    fillLists("outputs", inst.id, JSON.stringify(inst.outputs), () => inst.outputs.map(o => new Option(o.label, o.name)));
  }
  if (inst.sends_over) {
    const o = inst.output;
    sendsText = `${o && o.sending ? "Sending" : "Sends"} over ${inst.sends_over}` + (o && o.sender ? ` as "${o.sender}"` : "")
      + (o && o.waiting ? ` · waiting for ${o.waiting}: sending nothing` : "")     // nobody receives it, nothing wired in (#510)
      + frameText(o)
      + (pj && pj.showing ? ` · projector window ${pj.screen ? "on " + pj.screen : "in a window"}`
         + (pj.rate ? ` at ${pj.rate.toFixed(1)} Hz` : "") : "")
      + (inst.combine ? ` · ${inst.combine.size[0]}×${inst.combine.size[1]}, tiles: `      // a Combine's (combine.py)
         + inst.combine.tiles.map(t => `${t.n} ${t.name || "—"}`).join(", ") : "");
  }
  if (sendsText !== null) setText(u.sends, sendsText);
  if (u.fitBtn) {
    const fit = pj && pj.showing && pj.fit;
    setHidden(u.fitBtn, !fit);
    const fitData = fit ? JSON.stringify(fit) : "";
    if (u.fitBtn.dataset.fit !== fitData) u.fitBtn.dataset.fit = fitData;
    if (fit) setText(u.fitBtn, `Use the screen's size (${fit[0]} × ${fit[1]})`);
  }
  if (live) {                          // its body: built and in the page (cards)
    for (const p of inst.params) (u.rows[p.id] || (() => {}))(p);     // a Matrix's new spare: the grid has it
    if (u.grid && inst.matrix) u.grid.update(inst.matrix);
    if (u.layers && inst.layers) u.layers.update(inst.layers);
    if (u.buses) u.buses.update(routerSources(inst, s),
                                Object.fromEntries(inst.params.filter(p => CFG.router.buses.includes(p.id)).map(p => [p.id, Math.round(p.value)])),
                                (inst.pending || []).length > 0);
    u.presets.update(inst.presets || []);
    const measured = (s.measures || []).filter(m => m.group === inst.name);
    u.measures.update(measured);
    if (u.transport) u.transport.update(inst, measured, u.rowEls);
  }
  dimIdle(inst, !!s.thumbs_paused);
  showTally(u, inst);
}
// Work that reads layout (sizes, whether a pane is on screen), run in the next frame, after
// render's writes: reading it mid-render made the browser restyle and lay out a big patch's page
// (300 000 elements) once per read, ~40 ms each. A key queued twice in one frame runs once, last.
const layoutWork = new Map();
function afterLayout(key, fn) {
  if (!layoutWork.size) requestAnimationFrame(() => {
    const w = [...layoutWork.values()]; layoutWork.clear();
    for (const f of w) try { f(); } catch (e) { console.error(e); }      // one failing leaves the others to run
  });
  layoutWork.set(key, fn);
}
function render(s) {
  if (idleThumbs.size > s.instances.length)                   // a removed instance's thumbnail: let it go
    for (const [id, t] of idleThumbs) if (!t.isConnected) idleThumbs.delete(id);
  STATE = s;
  if (performance.now() > uiHeld) interfaceSize(s.interface);
  if (performance.now() > mouseNavHeld) mouseNavigation(s.mouse);
  $("hostError").textContent = s.host_error || "";
  inputBadges(s.input_switches);
  if (s.host_error) return tiles.update(s);
  blackoutBadge(s.blackout);
  $("gpuWarning").textContent = s.gpu_warning ? "GPU: " + s.gpu_warning : "";
  gpuAppsNote(s.gpu_apps);
  $("sessionError").textContent = s.session_error || "";
  const sig = s.instances.map(i => i.id + ":" + i.module + ":" + (i.inputs || []).length       // a Router's inputs grow
    + ":" + (i.layers ? i.layers.length : "")                     // a Compositor's layers grow
    + ":" + (i.plugin ? i.plugin.shape : "")                      // a plugin's labels, visibility, options
    + ":" + (i.params || []).map(p => p.id).join(" ")).join(",")   // a Mapping's surfaces' parameters come and go
    + JSON.stringify(((s.graph && s.graph.groups) || []).map(g => [g.id, g.thumb, g.members, g.controls]));   // Groups' panels
  if (sig !== structure) { structure = sig; buildInstances(s); }
  const shared = sharedParts(s), now = performance.now();
  const measured = s.measures !== drawnWith.measures || s.dmx !== drawnWith.dmx;
  drawnWith = {measures: s.measures, dmx: s.dmx};
  for (const inst of s.instances) {
    const u = updaters[inst.id];
    // unchanged since it was last drawn (the host resends only a changed instance, #508, and the
    // page keeps the rest as they were): skipped (#580)
    if (u.drawn && now - u.touched > TOUCHED_MS && sameEntry(u.drawn, inst) && sameEntry(u.shared, shared)
        && !(measured && u.built && !u.parked)) continue;
    drawInstance(inst, s, u, shared);
  }
  updateGroupPanels(s);
  renderClock(s.clock);
  renderLink(s.link);
  renderFps(s.fps);
  $("patchName").textContent = (s.patch_name || s.patch_file ? `Patch: ${s.patch_name || s.patch_file}` : "Patch: not saved") + (s.unsaved ? " •" : "");
  $("patchName").title = s.unsaved ? "Changed since it was opened or saved" : "";
  const sw = $("stageWhite");
  if (document.activeElement !== sw) sw.value = s.stage_white;
  $("stageWhiteVal").textContent = Math.round(s.stage_white) + " K";
  const osc = s.osc ? (s.osc.running ? `OSC in on ${s.osc.port}` : s.osc.error) : "";
  const ad = s.osc && s.osc.advertised;
  const listed = !ad ? "" : ad.name ? ` (listed as ${ad.name})` : ad.error ? ` (${ad.error})` : "";
  const fb = s.osc && s.osc.feedback ? `, feedback to ${s.osc.feedback.targets.join(", ") || "the next controller"}` : "";
  const rtp = s.midi.rtpmidi ? (s.midi.rtpmidi.running ? `rtpMIDI on ${s.midi.rtpmidi.port}` : s.midi.rtpmidi.error) : "";
  const usb = s.midi.usb_midi ? (s.midi.usb_midi.port ? `USB MIDI: ${s.midi.usb_midi.port}` : (s.midi.usb_midi.error || "USB MIDI: no port"))
                              : "USB MIDI needs python-rtmidi";
  const pads = !s.midi.pads || !s.midi.pads.pads.length ? "" : "Game controllers: " + s.midi.pads.pads.map(p => p.name).join(", ");
  const padMapped = (s.midi.mappings || []).some(m => m.port === "xinput");
  $("status").title = padMapped && s.midi.pads && !s.midi.pads.available ? `No game controllers: ${s.midi.pads.error}` : "";
  $("status").textContent = [s.renderer, osc + listed + fb, rtp, usb, pads, s.history_memory && s.history_memory.text,
                              `frame ${s.frame}`].filter(Boolean).join("  ·  ");
  updateMidiLearn(s.midi, s.instances);
  groupLibraryPanel.update(s);
  afterLayout("shaders", () => shaderManagerPanel.update(s));      // it asks whether it's on screen: read once per frame
  dmxPanel.update(s);
  oscMonitorPanel.update();
  nowPlayingPanel.update();
  audioPanel.update();
  mappingPane.update(s);
  canvasPane.update(s);
  matrixPane.update(s);
  performPane.update(s);
  viewerPanes.update(s);
  graphPane.update(s);
  tiles.update(s);
  foldCards(s);                         // and builds or parks the cards' bodies (cards)
  followSelection(s.selection);
  lastBusRouter = performRouter(s, lastBusRouter);
}

// The status line is hidden unless shown (a click on the menu row's frame rate, #perf), kept in this
// browser (localStorage), like MIDI Learn buttons.
const STATUS_KEY = "lumensynth.status_line";
function showStatusLine(on) {
  if (on !== undefined) localStorage.setItem(STATUS_KEY, on ? "on" : "off");
  const shown = localStorage.getItem(STATUS_KEY) === "on";
  document.body.classList.toggle("show-status", shown);
  $("perf").setAttribute("aria-pressed", String(shown));
}
$("perf").addEventListener("click", () => showStatusLine(localStorage.getItem(STATUS_KEY) !== "on"));
addEventListener("storage", e => { if (e.key === STATUS_KEY) showStatusLine(); });
showStatusLine();

// The FPS at the end of the status line (and, short, on the menu row, #perf), coloured as the host says (live.fps_level): amber when
// a frame's work takes over the headroom (File > Settings, 90% by default) of a frame, red when it
// takes longer than a frame and the fps drops. "(auto)": Automatic chose the target. "render a / b
// ms": a frame's full render cycle (live.FrameMeter) against the time a frame has at the target.
function renderFps(f) {
  const perf = $("perf");
  perf.className = f ? f.level : "";
  perf.textContent = !f ? "" : f.actual === null ? `${f.target} fps`
    : `${f.actual.toFixed(1)} fps  ${f.render_ms.toFixed(1)} ms`;
  const el = $("fps");
  el.className = f ? f.level : "";
  el.textContent = !f ? "" : f.actual === null ? `  ·  ${f.target} fps target`
    : `  ·  ${f.actual.toFixed(1)} / ${f.target} fps${f.setting === "auto" ? " (auto)" : ""}  ·  render ${f.render_ms.toFixed(1)} / ${(1000 / f.target).toFixed(1)} ms`;
}

