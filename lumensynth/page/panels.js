// ---------------------------------------------------------------- updates
// The update check (updater.py) runs in the host when the app starts, on its own thread; the main
// window asks what it found (GET /api/update) and offers a newer release in a banner, a test build
// (GitHub prerelease) only while the app is below 1.0. The Windows exe can install it in place and
// restart (can_install); elsewhere the banner links to the release page. Help > Check for updates
// asks again, and Help > Check for updates at start turns the check at start off or on.
const updates = (() => {
  let dismissed = null;
  const describe = u => `MagicLumenSynth ${u.version}${u.test_build ? " (test build)" : ""} is available; you have ${u.current}.`;
  const openPage = () => api("/api/update/open", {});
  async function install() {
    if (!confirm("Download and install the update now? MagicLumenSynth will restart: the picture and its outputs stop for a moment.")) return;
    const r = await api("/api/update/install", {});
    if (r.ok === false) alert(r.error);
    poll();
  }
  const busy = u => u && u.progress && !["idle", "error"].includes(u.progress.state);
  function show(u) {
    const b = $("updateBanner");
    b.textContent = "";
    if (!u) return;
    if (busy(u)) return b.append(u.progress.message);
    if (!u.available || u.version === dismissed) return;
    const btn = (label, fn) => Object.assign(document.createElement("button"), {textContent: label, onclick: fn});
    b.append(describe(u));
    if (u.progress && u.progress.state === "error") b.append(" " + u.progress.message);
    if (u.can_install) b.append(btn("Install & restart", install));
    b.append(btn("Release page", openPage), btn("Later", () => { dismissed = u.version; show(u); }));
  }
  let timer = null;
  async function poll() {
    clearTimeout(timer);
    const u = await api("/api/update").catch(() => null);
    show(u);
    timer = setTimeout(poll, busy(u) ? 500 : u && u.checking ? 2000 : 30000);
  }
  async function checkNow() {
    await api("/api/update/check", {});
    for (;;) {
      await new Promise(r => setTimeout(r, 500));
      const u = await api("/api/update");
      if (!u.checking) { dismissed = null; show(u); return u; }
    }
  }
  function start() { if (WINDOW === "main") poll(); }
  return {start, checkNow, describe, openPage, install};
})();
// The DMX pane (#121; dmx.py, settings.check_dmx): which protocol, network and universes DMX in
// listens on, whether it answers ArtPoll, and a monitor of one universe: its 512 channels (32 a
// row, brighter for more; hover for the number) and who sends it, how often, and who went quiet.
// It asks /api/dmx only while it's on screen.
const dmxPanel = (() => {
  let box = null, protocol, iface, universes, answer, status, pick, senders, grid, cells = [], busy = false, asked = 0;
  let maps, mapRows, mapHint, mapSays, mapsShown = "";      // DMX learn's mappings (#596)
  let refused = "";                         // why the last settings weren't kept, until the next change
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const field = (label, input, title) => { const l = el("label", {title}); l.append(label + " ", input); box.append(l); return input; };
  async function keep() {
    const doc = {protocol: protocol.value, interface: iface.value.trim(), answer_artpoll: answer.checked,
                 universes: universes.value.split(/[\s,]+/).filter(Boolean)};
    const r = await api("/api/dmx", {settings: doc});
    refused = r.ok ? "" : r.error;
    asked = 0;
  }
  function build() {
    box = el("div", {className: "box", id: "dmx"});
    box.append(el("h2", {textContent: "DMX"}));
    protocol = field("Protocol", el("select"), "Which DMX over the network to listen for");
    protocol.append(new Option("Art-Net", "artnet"), new Option("sACN", "sacn"), new Option("Both", "both"));
    iface = field("Network", el("input", {placeholder: "any", size: 14}),
                  "The IPv4 address of this computer on the lighting network (sACN joins its universes there); empty: any");
    universes = field("Universes", el("input", {placeholder: "e.g. 0, 1", size: 14}),
                      "The universes to watch, separated by commas. Nothing listens while none are listed");
    answer = field("Answer ArtPoll", el("input", {type: "checkbox"}),
                   "Reply to consoles looking for Art-Net nodes, so they send to this computer directly");
    for (const c of [protocol, iface, universes, answer]) c.onchange = keep;
    status = el("div");
    pick = el("select", {title: "The universe the monitor shows"});
    pick.onchange = () => { asked = 0; };
    senders = el("div", {className: "senders"});
    grid = el("div", {className: "dmx-grid"});
    for (let c = 1; c <= 512; c++) cells.push(grid.appendChild(el("span", {title: `ch ${c}`})));
    const mon = el("label"); mon.append("Monitor ", pick);
    box.append(status, buildMaps(), mon, senders, grid);
    $("parked").append(box);                // a pane: tiles places it
  }
  // DMX learn's mappings (#596): each DMX mapping's target, protocol, universe, channel, 16-bit
  // and a clear, all editable; the last row adds one by typing, for channels an LD gives over
  // comms. A parameter's MIDI learn button learns one from a fader too (midimap.py).
  const protocolPick = () => { const p = el("select"); p.append(new Option("Art-Net", "artnet"), new Option("sACN", "sacn")); return p; };
  const number = (min, max, title) => el("input", {type: "number", min, max, step: 1, title});
  function buildMaps() {
    maps = el("div", {className: "dmx-maps"});
    maps.append(el("h3", {textContent: "Mappings"}));
    mapHint = el("div", {className: "hint"});
    const table = el("table");
    const head = el("tr");
    for (const [t, title] of [["Target", "The parameter or Trigger the channel drives"], ["Protocol", ""],
                              ["Universe", "Art-Net from 0, sACN from 1"], ["Channel", "1 to 512"],
                              ["16-bit", "This channel coarse and the next one fine"], ["", ""]])
      head.append(el("th", {textContent: t, title}));
    mapRows = el("tbody");
    table.append(el("thead"), mapRows);
    table.tHead.append(head);
    mapSays = el("div", {className: "hint"});
    maps.append(mapHint, table, mapSays);
    return maps;
  }
  // What can be mapped, for the typed row: [{label, address}] from the patch's parameters and
  // Triggers; two boxes of one name are told apart by their ids.
  function targets(instances) {
    const out = [], named = {};
    for (const inst of instances || []) named[inst.name] = (named[inst.name] || 0) + 1;
    for (const inst of instances || [])
      for (const p of inst.params || [])
        if (CFG.midi_learn.types.includes(p.type))
          out.push({label: `${inst.name}${named[inst.name] > 1 ? ` (${inst.id})` : ""} · ${p.name || p.id.replace(/_/g, " ")}`,
                    address: paramAddress(inst.id, p.id)});
    return out;
  }
  const said = r => {
    mapSays.textContent = r && r.ok ? "" : (r && r.error) || "That didn't work";
    mapSays.className = r && r.ok ? "hint" : "hint bad";
    mapsShown = "";                         // redrawn from the host's mappings: a refused edit shows what is kept
  };
  function mapRow(m, instances) {
    const row = el("tr");
    const who = {address: m.target, args: m.args, value: m.value ?? null};
    const set = async change => said(await api("/api/midi/dmx", {...who, ...change}));
    const proto = protocolPick(), uni = number(0, 63999, "Universe"), ch = number(1, 512, "Channel");
    const fine = el("input", {type: "checkbox", title: "16-bit: this channel coarse and the next one fine"});
    proto.value = m.port; uni.value = m.universe; ch.value = m.channel; fine.checked = m.fine;
    proto.onchange = () => set({protocol: proto.value,          // sACN has no universe 0
                                ...(proto.value === "sacn" && Number(uni.value) < 1 ? {universe: 1} : {})});
    uni.onchange = () => { if (uni.value !== "") set({universe: Number(uni.value)}); };
    ch.onchange = () => { if (ch.value !== "") set({channel: Number(ch.value)}); };
    fine.onchange = () => set({fine: fine.checked});
    const clear = el("button", {className: "small", textContent: "×", title: "Clear this DMX mapping (its MIDI one stays)"});
    clear.onclick = async () => said(await api("/api/midi/clear", {...who, kind: "dmx"}));
    const name = targetName(m.target, m.value, m.args, instances);
    for (const c of [el("span", {textContent: name, title: m.target}), proto, uni, ch, fine, clear]) {
      const td = el("td");
      if (c.title === m.target) td.className = "target";
      td.append(c);
      row.append(td);
    }
    return row;
  }
  function addRow(instances) {
    const row = el("tr", {className: "add"});
    const list = el("datalist", {id: "dmxTargets"});
    const target = el("input", {className: "target", placeholder: "Add: a parameter…", title: "The parameter or Trigger to map a channel to: type its name and pick it from the list", autocomplete: "off"});
    target.setAttribute("list", "dmxTargets");
    target.onfocus = () => { list.replaceChildren(...targets(STATE && STATE.instances).map(t => new Option(t.label))); };
    const proto = protocolPick(), uni = number(0, 63999, "Universe"), ch = number(1, 512, "Channel");
    const fine = el("input", {type: "checkbox", title: "16-bit: this channel coarse and the next one fine"});
    uni.value = 0;
    const add = el("button", {className: "small", textContent: "Add", title: "Map that channel to that parameter (replacing its DMX mapping, if it has one)"});
    add.onclick = async () => {
      const typed = target.value.trim();
      const found = targets(STATE && STATE.instances).find(t => t.label.toLowerCase() === typed.toLowerCase());
      const address = found ? found.address : typed.startsWith("/") ? typed : "";
      if (!address) return said({ok: false, error: "Pick a parameter from the list"});
      if (uni.value === "" || ch.value === "") return said({ok: false, error: "Give its universe and channel"});
      const r = await api("/api/midi/dmx", {address, protocol: proto.value, universe: Number(uni.value),
                                            channel: Number(ch.value), fine: fine.checked});
      said(r);
      if (r && r.ok) { target.value = ""; ch.value = ""; fine.checked = false; }
    };
    const cells = [[target, list], [proto], [uni], [ch], [fine], [add]];
    for (const parts of cells) { const td = el("td"); td.append(...parts); row.append(td); }
    return row;
  }
  function drawMaps(s) {
    const midi = s.midi || {}, mine = (midi.mappings || []).filter(m => m.message === "dmx");
    const off = s.input_switches && s.input_switches.dmx === false;
    mapHint.textContent = off ? "DMX input is off (View > DMX input): these move nothing, and learn binds no channel"
      : midi.learning ? `Learning ${learningWhat(midi, s.instances || [])}: move a fader on the console (Esc cancels)`
      : mine.length ? "" : "None yet: click a parameter's MIDI button and move a fader, or type a channel below";
    mapHint.className = off || midi.learning ? "hint warn" : "hint";
    const sig = JSON.stringify([mine, (s.instances || []).map(i => i.name)]);
    const typing = maps.contains(document.activeElement) && document.activeElement.tagName === "INPUT"
      && document.activeElement.type !== "checkbox";
    if (sig === mapsShown || typing) return;                    // never under a hand typing
    mapsShown = sig;
    const add = mapRows.querySelector("tr.add");
    mapRows.replaceChildren(...mine.map(m => mapRow(m, s.instances || [])), add || addRow());
  }
  async function look() {
    busy = true;
    try {
      const [p, u] = (pick.value || "/").split("/");
      const r = await api(`/api/dmx?protocol=${encodeURIComponent(p)}&universe=${encodeURIComponent(u)}`);
      const idle = el => document.activeElement !== el;
      if (idle(protocol)) protocol.value = r.settings.protocol;
      if (idle(iface)) iface.value = r.settings.interface;
      if (idle(universes)) universes.value = r.settings.universes.join(", ");
      if (idle(answer)) answer.checked = r.settings.answer_artpoll;
      const on = Object.entries(r.status.listening).map(([k, port]) => `${k === "artnet" ? "Art-Net" : "sACN"} on ${port}`);
      const bad = refused || r.status.error;
      status.textContent = bad || (on.length ? "Listening: " + on.join(", ") : "Not listening: add a universe to watch");
      status.className = bad ? "bad" : "";
      const m = r.monitor;
      senders.textContent = !m ? "" : !m.senders.length ? "Nothing received yet"
        : m.senders.map(x => `${x.name}${x.name !== x.ip ? " (" + x.ip + ")" : ""}: ${x.quiet ? "quiet, holding its last values" : x.rate + "/s"}`).join(" · ");
      cells.forEach((c, i) => {
        const v = m ? m.channels[i] : 0;
        c.style.background = `rgb(${v},${v},${v})`;
        c.title = `ch ${i + 1}: ${v}`;
      });
    } catch (e) { /* the app is stopping */ }
    busy = false;
  }
  function update(s) {
    if (!box) build();
    if (s.midi) drawMaps(s);
    const list = (s.dmx && s.dmx.universes) || [];
    const sig = JSON.stringify(list);
    if (pick.dataset.sig !== sig) {
      pick.dataset.sig = sig;
      const was = pick.value;
      pick.replaceChildren(...list.map(u => new Option(u.group, `${u.protocol}/${u.universe}`)));
      if (list.some(u => `${u.protocol}/${u.universe}` === was)) pick.value = was;
    }
    afterLayout("dmx", () => {                // whether it's on screen: a layout read, after render's writes
      if (box.offsetParent !== null && !busy && Date.now() - asked > 250) { asked = Date.now(); look(); }
    });
  }
  return {update};
})();

// The Now playing pane (layout "now_playing", scoobiekw/MagicLumenSynth#905; View > Now playing shows
// it): the running Media with their time remaining (GET /api/now_playing: now_playing.py), as the
// read-only page others open draws them (now_playing.js). It asks only while it's on screen.
const nowPlayingPanel = (() => {
  let box = null, view, busy = false, asked = 0;
  function build() {
    box = Object.assign(document.createElement("div"), {className: "box", id: "now_playing"});
    const share = Object.assign(document.createElement("button"), {className: "small np-share", textContent: "Share…",
      title: "A page with this list for others in the production, on their own phones: its link and QR code"});
    share.onclick = () => menubar.settings("Now playing page");
    const list = document.createElement("div");
    box.append(share, Object.assign(document.createElement("h2"), {textContent: "Now playing"}), list);
    view = nowPlayingView(list);
    $("parked").append(box);                // a pane: tiles places it
  }
  async function look() {
    busy = true;
    const sent = performance.now();
    try { const answer = await api("/api/now_playing"); view.take(answer, (sent + performance.now()) / 2); }
    catch (e) { /* the app is stopping */ }
    busy = false;
  }
  function update() {
    if (!box) build();
    afterLayout("nowPlaying", () => {         // whether it's on screen: a layout read, after render's writes
      if (box.offsetParent === null) return;
      view.draw();
      if (!busy && Date.now() - asked > 250) { asked = Date.now(); look(); }
    });
  }
  return {update};
})();

// The OSC monitor pane (layout "monitor", MagicLumenSynth#145; View > OSC monitor shows it): the
// latest OSC messages and mapped MIDI and controller controls (GET /api/monitor:
// messages.ControlMonitor), newest first, each marked applied or ignored with the host's reason. A
// stream to one address is one line, with its latest value and how many came. The page's own edits
// aren't listed. It asks only while it's on screen, and the host keeps nothing once it stops asking.
// The list holds still while the pointer is over it, so a line can be read, hovered or selected.
const oscMonitorPanel = (() => {
  let box = null, list, count, ignoredOnly, rev = null, entries = [], busy = false, asked = 0, held = false;
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const shown = a => a.map(v => typeof v === "number" && !Number.isInteger(v) ? v.toFixed(3) : String(v)).join(" ");
  const clock = t => new Date(t * 1000).toLocaleTimeString([], {hour12: false});
  function build() {
    box = el("div", {className: "box", id: "monitor"});
    box.append(el("h2", {textContent: "OSC monitor"}));
    const bar = el("div", {className: "monitor-bar"});
    const only = el("label", {title: "List only the messages the host ignored"});
    ignoredOnly = el("input", {type: "checkbox"});
    ignoredOnly.onchange = draw;
    only.append(ignoredOnly, " Ignored only");
    const clear = el("button", {textContent: "Clear", title: "Empty the list"});
    clear.onclick = async () => {
      try { await api("/api/monitor", {clear: true}); } catch (e) { return; }    /* the app is stopping */
      rev = null; entries = []; draw();
    };
    count = el("span", {className: "unit"});
    bar.append(only, clear, count);
    list = el("div", {className: "monitor-list", title: "Newest first; it holds still while the pointer is over it"});
    list.onmouseenter = () => { held = true; };
    list.onmouseleave = () => { held = false; draw(); };
    box.append(bar, list);
    $("parked").append(box);                // a pane: tiles places it
  }
  function draw() {
    const rows = ignoredOnly.checked ? entries.filter(e => !e.ok) : entries;
    const ignored = entries.filter(e => !e.ok).length;
    count.textContent = entries.length ? `${entries.length} listed, ${ignored} ignored` : "";
    if (!rows.length) {
      list.replaceChildren(el("div", {className: "monitor-empty", textContent: entries.length ? "Nothing ignored"
        : "Nothing yet: OSC messages, and MIDI and controller controls mapped by Learn, show here as they arrive"}));
      return;
    }
    list.replaceChildren(...rows.map(e => {
      const row = el("div");
      const msg = `${e.address || "(no address)"} ${shown(e.args)}`.trim();
      row.append(el("span", {className: "when", textContent: clock(e.t)}),
                 el("span", {className: "from", textContent: e.from ? `${e.source} ${e.from}` : e.source}),
                 el("span", {className: "msg", textContent: msg, title: msg}),
                 el("span", {className: "count", textContent: e.count > 1 ? `×${e.count}` : ""}),
                 el("span", {className: e.ok ? "ok" : "no", textContent: e.ok ? "applied" : `ignored: ${e.why}`}));
      return row;
    }));
  }
  async function look() {
    busy = true;
    try {
      const r = await api("/api/monitor" + (rev === null ? "" : "?rev=" + rev));
      if (r.ok && !r.same) { rev = r.rev; entries = r.entries; if (!held) draw(); }
    } catch (e) { /* the app is stopping */ }
    busy = false;
  }
  function update() {
    if (!box) { build(); draw(); }
    afterLayout("monitor", () => {            // whether it's on screen: a layout read, after render's writes
      if (box.offsetParent !== null && !busy && Date.now() - asked > 250) { asked = Date.now(); look(); }
    });
  }
  return {update};
})();

// The Audio pane (MagicLumenSynth#123, #124; audio.py, settings.check_audio): the device (inputs
// first, then output devices, "(what it plays)"; none: nothing captures), the input trim, the
// band edges, and four live meters, Level,
// Low, Mid and High, each the peak since the last ask on the fixed -60..0 dBFS scale the
// Measurements audio/level ... audio/high read (0..1). It asks /api/audio only while it's on
// screen, and lists the devices again each time the device list is left (never while it's open).
const audioPanel = (() => {
  let box = null, device, trim, edges = [], status, meters = {}, busy = false, asked = 0, listed = null, wantList = true;
  let refused = "";                         // why the last settings weren't kept, until the next change
  const NONE = "";                          // the device list's "None": nothing captures
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const field = (label, input, title) => { const l = el("label", {title}); l.append(label + " ", input); box.append(l); return input; };
  const key = (name, hostApi, kind) => JSON.stringify([name, hostApi, kind || "input"]);
  async function keep() {
    const [name, hostApi, kind] = device.value === NONE ? ["", "", "input"] : JSON.parse(device.value);
    const doc = {device: name, api: hostApi, kind, trim: trim.value, edges: edges.map(e => e.value)};
    const r = await api("/api/audio", {settings: doc});
    refused = r.ok ? "" : r.error;
    asked = 0;
  }
  function build() {
    box = el("div", {className: "box", id: "audio"});
    box.append(el("h2", {textContent: "Audio"}));
    device = field("Device", el("select"), "Where the audio Measurements come from: the left channel of an input, or of what an output device plays");
    device.onblur = () => { wantList = true; };     // listed again once closed: never while it's open
    trim = field("Input trim dB", el("input", {type: "number", step: 0.5, size: 5}),
                 "Added to every reading: raise a quiet input, lower a hot one (the scale stays -60..0 dBFS)");
    const row = el("label", {className: "edges", title: "Low lies between the first two, Mid the next two, High the last two"});
    row.append("Bands Hz ");
    for (let n = 0; n < 4; n++) { const e = el("input", {type: "number", step: 1, min: 10, max: 24000}); edges.push(e); row.append(e, " "); }
    box.append(row);
    for (const c of [device, trim, ...edges]) c.onchange = keep;
    status = el("div");
    box.append(status);
    for (const [k, label] of [["level", "Level"], ["low", "Low"], ["mid", "Mid"], ["high", "High"]]) {
      const m = el("div", {className: "meter", title: `Audio · ${label}: what a Follower of it reads`});
      const fill = el("i"), bar = el("div", {className: "bar"}), db = el("span");
      bar.append(fill);
      m.append(el("span", {textContent: label}), bar, db);
      box.append(m);
      meters[k] = {fill, db};
    }
    $("parked").append(box);                // a pane: tiles places it
  }
  function listDevices(found, s) {
    listed = found;
    const was = s.device ? key(s.device, s.api, s.kind) : NONE;
    device.replaceChildren(new Option("None", NONE));
    const groups = new Map();               // inputs, one group per host API, best first (audio.devices)
    for (const d of found.filter(d => d.kind === "input")) {
      if (!groups.has(d.api)) groups.set(d.api, device.appendChild(el("optgroup", {label: `Inputs · ${d.api}`})));
      groups.get(d.api).append(new Option(d.name, key(d.name, d.api, d.kind)));
    }
    const outputs = found.filter(d => d.kind === "output");   // what each plays (WASAPI loopback)
    if (outputs.length) {
      const g = device.appendChild(el("optgroup", {label: "Output devices (what it plays)"}));
      for (const d of outputs) g.append(new Option(`${d.name} (what it plays)`, key(d.name, d.api, d.kind)));
    }
    if (was !== NONE && ![...device.options].some(o => o.value === was))
      device.append(new Option(`${s.device}${s.kind === "output" ? " (what it plays)" : ""}${s.api ? " · " + s.api : ""} (not found)`, was));
  }
  async function look() {
    busy = true;
    try {
      const idle = el => document.activeElement !== el;
      const r = await api("/api/audio" + (wantList && idle(device) ? "?devices=1" : ""));
      const s = r.settings;
      if (r.devices) { wantList = false; listDevices(r.devices, s); }
      if (idle(device) && listed) {
        const want = s.device ? key(s.device, s.api, s.kind) : NONE;
        if (![...device.options].some(o => o.value === want)) listDevices(listed, s);
        device.value = want;
      }
      if (idle(trim)) trim.value = s.trim;
      edges.forEach((e, n) => { if (idle(e)) e.value = s.edges[n]; });
      const c = r.status.capturing, bad = refused || r.status.error;
      status.textContent = bad || (c ? `Capturing ${c.kind === "output" ? "what " + c.name + " plays" : c.name} at ${Math.round(r.status.samplerate)} Hz`
                                     : "Not capturing: choose a device");
      status.className = bad ? "bad" : "";
      for (const [k, m] of Object.entries(meters)) {
        const v = r.meters ? r.meters[k] : 0;
        m.fill.style.width = `${Math.round(v * 100)}%`;
        m.db.textContent = v > 0 ? `${(v * 60 - 60).toFixed(1)} dB` : "-inf";
      }
    } catch (e) { /* the app is stopping */ }
    busy = false;
  }
  function update() {
    if (!box) build();
    afterLayout("audio", () => {              // whether it's on screen: a layout read, after render's writes
      if (box.offsetParent !== null && !busy && Date.now() - asked > 100) { asked = Date.now(); look(); }
    });
  }
  return {update};
})();

