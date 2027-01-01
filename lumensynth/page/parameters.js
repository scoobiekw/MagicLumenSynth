// An input's Measurements (a Tracker's x, y, area...), with their live values, and a switch on
// each to send it out over OSC, on the feedback port (Host.measure_address says where).
function measuresGroup() {
  // Each Measurement: its value, OSC out (#117), and the Triggers it fires crossing a level (#120)
  const el = Object.assign(document.createElement("div"), {className: "group", hidden: true});
  let names = "";
  const boxes = {}, readouts = {}, levels = [];
  const triggerLabel = t => {
    const inst = t.instance && STATE.instances.find(i => i.id === t.instance);
    const who = inst ? inst.name : "Host";
    if (t.trigger === "swap") {
      const g = ((STATE.graph || {}).groups || []).find(g => g.id === t.instance);
      return `${g ? g.name : t.instance}: Swap to "${t.args[0]}"`;
    }
    const scaled = /^(.+)\/(halve|double)$/.exec(t.trigger);     // a rate's ÷2 or ×2 (#279)
    if (scaled) return `${who}: ${scaled[1].replace(/_/g, " ")} ${scaled[2] === "halve" ? "÷2" : "×2"}`;
    return t.trigger === "look" ? `${who}: ${t.args[1]} on ${t.args[0]} (Look, deprecated)` : `${who}: ${t.trigger}`;
  };
  const libraryNames = () => (STATE.group_library || []).map(g => g.name);
  const choices = () => {                     // every Trigger, a Group's swap once per library Group
    const out = [];
    for (const t of STATE.triggers || []) {
      if (!t.args) { out.push({target: t.address, args: [], label: triggerLabel(t)}); continue; }
      if (t.trigger === "swap") {
        for (const name of libraryNames())
          out.push({target: t.address, args: [name], label: triggerLabel({...t, args: [name]})});
        continue;
      }
      const inst = STATE.instances.find(i => i.id === t.instance);   // the Look alias: per input, per name
      for (const input of (inst && inst.inputs) || [])
        for (const name of libraryNames())
          out.push({target: t.address, args: [input, name], label: triggerLabel({...t, args: [input, name]})});
    }
    return out;
  };
  const number = (value, title, onset) => {
    const n = Object.assign(document.createElement("input"), {type: "number", step: 0.01, value, title});
    n.style.width = "4.5em";
    n.onchange = () => onset(parseFloat(n.value));
    return n;
  };
  const update = list => {
    const sig = JSON.stringify([list.map(m => [m.name, m.triggers.map(t => [t.index, t.target, t.args])]),
                                (STATE.triggers || []).map(t => t.address), libraryNames()]);
    if (sig !== names) {
      names = sig;
      levels.length = 0;
      el.replaceChildren(Object.assign(document.createElement("h3"), {textContent: "Measurements"}));
      for (const m of list) {
        const row = Object.assign(document.createElement("div"), {className: "param"});
        const label = Object.assign(document.createElement("span"), {className: "label", textContent: m.label, title: m.name});
        readouts[m.name] = Object.assign(document.createElement("span"), {className: "val"});
        const box = boxes[m.name] = Object.assign(document.createElement("input"), {type: "checkbox"});
        box.onchange = () => send(CFG.control.measure_send, m.name, box.checked ? 1 : 0);
        const out = document.createElement("label");
        out.title = "Send it out over OSC, on the feedback port";
        out.append(box, " OSC out");
        const add = document.createElement("select");
        add.title = "Fire a Trigger when this Measurement crosses a level (rising, or falling with falls ticked)";
        const options = choices();
        add.append(new Option("+ Trigger…", ""), ...options.map((c, n) => new Option(c.label, n)));
        add.onchange = () => {
          const c = options[add.value];
          if (c) send(CFG.control.measure_trigger + "add", m.name, c.target, ...c.args);
          add.value = "";
        };
        row.append(label, readouts[m.name], out);
        el.append(row);
        const line = () => {                  // a line under the row: its mappings, then the picker
          const d = document.createElement("div");
          Object.assign(d.style, {display: "flex", alignItems: "center", gap: "6px", margin: "0 0 4px 12px"});
          return d;
        };
        for (const t of m.triggers) {
          const fires = line();
          const what = Object.assign(document.createElement("span"), {className: "label",
            textContent: "↳ " + triggerLabel({...(STATE.triggers || []).find(x => x.address === t.target) || {trigger: t.target}, args: t.args}),
            title: `Fires ${t.target} once as ${m.label} rises (or with falls, falls) past the level; again only after it is back past the level by the gap`});
          const level = number(t.level, "Fires as it passes this", v => send(CFG.control.measure_trigger + "set", t.index, v, gap.valueAsNumber));
          const gap = number(t.gap, "Re-arms once it is back this far the other side of the level", v => send(CFG.control.measure_trigger + "set", t.index, level.valueAsNumber, v));
          // falls: fire on the way down past the level (a Media's remaining time reaching 5 s)
          const fall = Object.assign(document.createElement("input"), {type: "checkbox", checked: !!t.falls});
          fall.onchange = () => send(CFG.control.measure_trigger + "set", t.index, level.valueAsNumber, gap.valueAsNumber, fall.checked ? 1 : 0);
          const falls = Object.assign(document.createElement("label"), {title: "Fire as it falls past the level, not as it rises"});
          falls.append(fall, "falls");
          levels.push([t, level, gap, fall]);
          const remove = Object.assign(document.createElement("button"), {textContent: "✕", title: "Stop firing this Trigger"});
          remove.onclick = () => send(CFG.control.measure_trigger + "remove", t.index);
          Object.assign(what.style, {flex: "1", minWidth: "0", overflow: "hidden", textOverflow: "ellipsis",
                                     whiteSpace: "nowrap", color: "var(--dim)"});
          fires.append(what, "level", level, "gap", gap, falls, remove);
          el.append(fires);
        }
        const adding = line();
        adding.append(add);
        el.append(adding);
      }
      el.hidden = !list.length;
    }
    const now = Object.fromEntries(list.flatMap(m => m.triggers.map(t => [t.index, t])));
    for (const [t, level, gap, fall] of levels) {
      const live = now[t.index];
      if (!live) continue;
      if (document.activeElement !== level) level.value = live.level;
      if (document.activeElement !== gap) gap.value = live.gap;
      fall.checked = !!live.falls;
    }
    for (const m of list) {
      setText(readouts[m.name], fmt(m.value));
      if (document.activeElement !== boxes[m.name]) boxes[m.name].checked = m.send;
    }
  };
  return {el, update};
}

// Min/Max (#284): an instance's (or Group's) panel shows each float's Range to set, Min and Max;
// which panels show it stays across rebuilds.
const rangeEditing = new Set();
function rangeButton(box, id) {
  const b = Object.assign(document.createElement("button"), {className: "small rangemode", textContent: "Min/Max",
    title: "Set each parameter's Range in this patch: its slider, MIDI and OSC /norm cover Min..Max, and values outside it clamp"});
  const show = () => { const on = rangeEditing.has(id); box.classList.toggle("ranges", on); b.classList.toggle("on", on); };
  b.onclick = () => { rangeEditing.has(id) ? rangeEditing.delete(id) : rangeEditing.add(id); show(); };
  show();
  return b;
}

let updaters = {};
// What the Parameters pane shows: the box selected in the node graph (any window's: App.select)
// alone, with the pinned cards (their Pin button, kept in this browser). With none selected: what
// matches the filter typed in its bar, whole cards or only the parameters that do, or, nothing
// typed, a line for each box. Every card used to stand under the others, and in a patch of a
// hundred a scroll that went too far lost the one just picked.
const PINS_KEY = "lumensynth.params.pins";
const pins = () => new Set(JSON.parse(localStorage.getItem(PINS_KEY) || "[]"));
// The filter against one card: every word typed is in the card's own text (its name, Group, module)
// or in a parameter's ({id, text}). [] where the card's has them all (all of it shows), else the ids
// of the parameters that have the rest, null where none does.
function paramsMatch(query, card, params) {
  const has = (text, word) => text.toLowerCase().includes(word);
  const rest = query.toLowerCase().split(/\s+/).filter(w => w && !has(card, w));
  if (!rest.length) return [];
  const hits = params.filter(p => rest.every(w => has(p.text, w))).map(p => p.id);
  return hits.length ? hits : null;
}
const paramsPick = {bar: null, input: null, all: null, note: null, typed: "",
                    first: null,            // the first card the filter matches
                    dropped: null,          // the selection ("n") let go here, until the host's word of it comes
                    listTop: 0, alone: false};      // how far the list was scrolled when a box was picked from it
function selectedCard(s) {                  // the selected box's id, while it has a card
  const sel = s.selection;
  if (sel && sel.n !== paramsPick.dropped) paramsPick.dropped = null;     // (a restarted app counts from 0 again)
  const id = sel && sel.n !== paramsPick.dropped ? sel.instance : null;
  return id && (updaters[id] || groupUpdaters[id]) ? id : null;
}
function dropSelection() {                  // sent even with none selected here: a click just before may be on its way
  if (!STATE || !STATE.selection) return;
  paramsPick.dropped = STATE.selection.n;
  selectBox({instance: null});
  foldCards(STATE);
}
function paramsBar() {                      // one bar, kept as the cards are made again (what is typed in it stays)
  const p = paramsPick;
  if (p.bar) return p.bar;
  p.bar = Object.assign(document.createElement("div"), {className: "params-bar"});
  p.all = Object.assign(document.createElement("button"), {className: "small", type: "button", id: "paramsAll", textContent: "‹ All", hidden: true,
    title: "Back to every box, or to what the filter matches (as a click on the node graph's background)"});
  const none = () => { if (window.graphSelectNone) window.graphSelectNone(); dropSelection(); };
  const toTop = () => { const body = $("instances").closest(".tile-body"); if (body) body.scrollTop = 0; };
  p.all.onclick = none;
  p.input = Object.assign(document.createElement("input"), {type: "text", id: "paramsFilter", placeholder: "Filter boxes and parameters",
    title: "Show the boxes and parameters with every word typed: a box's name, its Group or module, a parameter's name or heading. Enter opens the first, Esc clears it"});
  p.input.oninput = () => { p.typed = p.input.value; p.listTop = 0; toTop(); if (STATE && selectedCard(STATE)) none(); else if (STATE) foldCards(STATE); };
  p.input.onkeydown = e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); p.input.value = p.typed = ""; if (STATE) foldCards(STATE); }
    if (e.key === "Enter" && p.first) selectBox({instance: p.first, show: false});
  };
  p.note = Object.assign(document.createElement("span"), {className: "note", hidden: true, textContent: "Nothing matches"});
  p.bar.append(p.all, p.input, p.note);
  return p.bar;
}
function pinButton(iid) {
  const b = Object.assign(document.createElement("button"), {className: "small pin", type: "button", textContent: "Pin",
    title: "Keep this card in view whichever box is selected"});
  b.classList.toggle("on", pins().has(iid));
  b.onclick = e => {
    e.stopPropagation();                    // not a click on the header (which selects the box)
    const set = pins();
    if (set.has(iid)) set.delete(iid); else set.add(iid);
    localStorage.setItem(PINS_KEY, JSON.stringify([...set]));
    b.classList.toggle("on", set.has(iid));
    if (STATE) foldCards(STATE);
  };
  return b;
}
function foldCards(s) {
  const p = paramsPick, one = selectedCard(s), kept = pins(), words = one ? "" : p.typed.trim(), inGroup = {};
  const groups = (s.graph && s.graph.groups) || [], scroller = $("instances").closest(".tile-body");
  if (one) kept.add(one);
  if (one && !p.alone && scroller) p.listTop = scroller.scrollTop;
  for (const g of groups) for (const m of g.members) inGroup[m] = g.name;
  const byId = new Map(s.instances.map(i => [i.id, i]));
  p.first = null;
  const set = (u, card, params) => {        // open, a line, some of its parameters, or not there
    const open = kept.has(u.box.dataset.id), hits = words ? paramsMatch(words, card, params()) : null;
    u.box.classList.toggle("off", !open && !!(one || words && !hits));
    u.box.classList.toggle("folded", !open && !one && !words);
    if (hits && !p.first) p.first = u.box.dataset.id;
    showHits(u, !open && hits && hits.length ? hits : null);
  };
  for (const i of s.instances) {
    const u = updaters[i.id];
    if (u) set(u, `${i.name} ${inGroup[i.id] || ""} ${i.module} ${i.module_id} ${i.id}`, () => i.params.filter(q => !q.hidden && (!q.shown_by || shownBy(i, q.shown_by)) && !paramAbsent(i, q.id))
      .map(q => ({id: q.id, text: `${q.name || ""} ${q.id.replace(/_/g, " ")} ${q.group || ""}`})));
  }
  for (const g of groups) {
    const u = groupUpdaters[g.id];
    if (u) set(u, `${g.name} Group ${g.id}`, () => g.controls.filter(c => !paramAbsent(byId.get(c.param[0]), c.param[1])).map(c => ({id: c.id, text: c.name || ""})));
  }
  setHidden(p.all, !one);
  setHidden(p.note, !words || !!p.first);
  cards.update(s);                          // an open card near the screen builds its body, any other parks it
  if (!one && p.alone && scroller) afterLayout("paramsTop", () => scroller.scrollTo({top: p.listTop}));    // back where the list was
  p.alone = !!one;
}
// A parameter its card hides now: an NDI camera's Zoom and the like, for a source that doesn't take PTZ
function paramAbsent(inst, id) { const ndi = inst && inst.ndi_ptz; return !!ndi && !ndi.supported && ndi.params.includes(id); }
// Show only the parameters `hits` (ids; null: all of them) of a card. One that something else than a
// row of its own shows (a grid, a Compositor's layers) has the whole card shown.
function showHits(u, hits) {
  const rows = u.rowEls || {}, built = u.built !== false, some = !!hits && !(built && hits.some(id => !rows[id]));
  u.box.classList.toggle("some", some);
  if (some && u.someHeight !== hits.length) u.box.style.setProperty("--some-height", `${60 + 31 * (u.someHeight = hits.length)}px`);
  const sig = built ? `${some} ${some ? hits.join() : ""}` : "";
  if (u.hits === sig) return;
  u.hits = sig;
  const heads = new Map();
  for (const [id, row] of Object.entries(rows)) {
    const hit = some && hits.includes(id);
    row.classList.toggle("hit", hit);
    heads.set(row.parentNode, heads.get(row.parentNode) || hit);
  }
  for (const [head, hit] of heads) if (head) head.classList.toggle("hit", hit);
}

// Which instance cards have their body built (#580). The Performance instrument's 104 cards held
// about 67,000 elements, and every one is restyled with any change to the page, so a card builds its
// body (buildBody) only while it is on screen or within a screen of it, and not folded (Selected box
// only), or its box is selected in the node graph. A card that leaves parks its body: it is taken
// out of the page whole, kept as it was (an open modulator, the Min/Max boxes), and put back when the
// card comes near again, then drawn in full. A card without its body keeps its height (the height
// it had, or one guessed from its rows before it was ever built), so the pane's scrollbar and what
// is on screen stay put.
const cards = (() => {
  let observer = null, root, selected = null;
  const near = new Set();                     // ids of the cards on screen or within a screen of it
  // The guess, fitted to the Performance instrument's cards in a pane about 570 px wide, then scaled
  // by how the cards built so far compare with theirs (a narrow pane wraps each row onto two lines).
  let measured = 0, guessed = 0, scaled = 1, learnQueued = false;
  // A browser without scroll anchoring (Safari, the Mac app's WKWebView) would move what is on screen
  // when a card above it builds and changes height: the scroll follows it here instead.
  const ANCHORED = CSS.supports("overflow-anchor", "auto");
  let grown = [];                             // without anchoring: the cards just built, with the height they held
  const wanted = u => u.id === selected || (near.has(u.id) && !u.box.classList.contains("folded"));
  function measure(u, h) {                    // a built card's height, to keep when it parks
    h = unzoom(h);
    if (!h || u.box.classList.contains("folded") || u.box.classList.contains("some")) return;
    if (!u.measured) { u.measured = true; measured += h; guessed += u.guess; }
    u.height = h;
  }
  function holdHeight(u, h) {                 // the card without its body keeps this height
    u.box.style.setProperty("--card-height", `${Math.round(h)}px`);
    u.box.classList.add("parked");
  }
  function show(u) {
    const inst = STATE && STATE.instances.find(i => i.id === u.id);
    if (!inst) return;
    const was = u.height;                     // the height it held without its body
    if (!u.built) buildBody(inst, u);
    else {
      u.box.append(...u.parked.childNodes);
      u.parked = null;
      if (midiLearnShown()) buildLearnSlots(u.box);    // learn was shown while it was parked
      midiShown = "";                         // its learn buttons: drawn again
    }
    u.box.classList.remove("parked");
    afterLayout("cards", () => {              // the cards built now, measured in the next frame
      for (const v of Object.values(updaters)) if (v.built && !v.parked && v.box.isConnected) measure(v, v.box.getBoundingClientRect().height);
      const moved = grown; grown = [];
      if (!root) return;
      const top = root.getBoundingClientRect().top;
      for (const [v, was] of moved) {
        const r = v.box.getBoundingClientRect();
        if (r.bottom <= top) root.scrollTop += unzoom(r.height) - was;    // above what is on screen
      }
    });
    u.drawn = null;
    drawInstance(inst, STATE, u, sharedParts(STATE));
    if (!learnQueued) {                       // the learn buttons, once for all the cards shown together
      learnQueued = true;
      queueMicrotask(() => { learnQueued = false; if (STATE && STATE.midi) updateMidiLearn(STATE.midi, STATE.instances); });
    }
    if (!ANCHORED) grown.push([u, was]);
  }
  function park(u) {
    // not while something in it has the focus (typing in it), or its Router's bus pop-out is open
    if (u.box.contains(document.activeElement) || u.box.querySelector(".popover:not([hidden])")) return;
    const holder = document.createElement("div");
    holder.parked = true;                     // its learn buttons stay listed (updateMidiLearn)
    while (u.err.nextSibling) holder.append(u.err.nextSibling);
    u.parked = holder;
    holdHeight(u, u.height);
  }
  function sync(u) {
    const want = wanted(u), live = u.built && !u.parked;
    if (want && !live) show(u);
    else if (!want && live) park(u);
  }
  function watch() {                          // the Parameters pane's scroller, or none while it isn't shown
    const r = $("instances").closest(".tile-body");
    if (r === root) return;
    root = r;
    if (observer) observer.disconnect();
    observer = null;
    near.clear();
    if (!r) return;
    observer = new IntersectionObserver(entries => {
      for (const e of entries) {
        const u = updaters[e.target.dataset.id];
        if (!u || u.box !== e.target) continue;
        if (e.isIntersecting) near.add(u.id); else near.delete(u.id);
        if (u.built && !u.parked) measure(u, e.boundingClientRect.height);
        sync(u);
      }
    }, {root: r, rootMargin: "100% 0px"});
    for (const u of Object.values(updaters)) observer.observe(u.box);
  }
  return {
    // a card just made, without its body: as high as its rows will be, about
    unbuilt(u, inst) {
      const shown = inst.params.filter(p => !p.hidden);
      const groups = new Set(shown.map(p => p.group || "Other")).size;
      u.guess = inst.matrix ? 300                 // its grid is in the Matrix pane
        : 300 + 31 * shown.length - 16 * groups + (inst.inputs && inst.inputs.length ? 30 + 13 * inst.inputs.length : 0);
      u.height = u.guess * scaled;
      holdHeight(u, u.height);
    },
    restart() { root = undefined; measured = guessed = 0; scaled = 1; watch(); },  // the cards were made again
    // each poll, after the cards are drawn and folded: build or park any whose turn it is
    update(s) {
      watch();
      selected = (s.selection && s.selection.instance) || null;
      const scale = guessed ? measured / guessed : 1;
      const rescale = Math.abs(scale / scaled - 1) > 0.1;
      if (rescale) scaled = scale;
      for (const u of Object.values(updaters)) {
        if (rescale && !u.built) holdHeight(u, u.height = u.guess * scaled);
        sync(u);
      }
    },
    show(id) { const u = updaters[id]; if (u && !(u.built && !u.parked)) show(u); },
  };
})();

function buildInstances(state) {
  const root = $("instances");
  for (const u of Object.values(updaters)) if (u.parked) u.parked.parked = false;    // let its learn buttons go
  const typing = document.activeElement === paramsPick.input && paramsPick.input;
  root.textContent = "";
  root.append(paramsBar());
  if (typing) typing.focus();
  updaters = {};
  previewers = [];
  for (const inst of state.instances) {
    const box = document.createElement("div");
    box.className = "box instance"; box.dataset.id = inst.id;
    const head = document.createElement("div"); head.className = "head";
    const thumb = Object.assign(document.createElement("img"), {className: "thumb", alt: inst.name});
    previewers.push(previewLoop(thumb, inst.id));
    const names = document.createElement("div");
    names.innerHTML = `<div class="title"></div><div class="module"></div>`;
    names.firstChild.textContent = inst.name;
    names.firstChild.title = `${inst.name}: double-click to rename`;
    names.firstChild.ondblclick = () => renamePanel(names.firstChild, inst.id);
    const [short, shortUpdate] = shortLabelField(inst.id);
    names.firstChild.after(short);
    shortUpdate(inst);
    names.lastChild.textContent = `${inst.module} - ${inst.id}`;
    if (inst.about) {                     // what a shader says of itself (shader_sources.py): credit first
      const about = Object.fromEntries(inst.about);
      const line = Object.assign(document.createElement("div"), {className: "module",
        textContent: about.credit || about.description || about.categories || about.license || about.needs || ""});
      line.title = inst.about.map(([k, v]) => `${k[0].toUpperCase() + k.slice(1)}: ${v}`).join("\n");
      names.append(line);
    }
    if (inst.plugin) {                    // an FFGL plugin (ffgl_host.py): Reload makes a fresh instance
      const reload = Object.assign(document.createElement("button"), {className: "small", textContent: "Reload",
        title: "A fresh instance of the plugin (one that was disabled runs again)"});
      reload.onclick = async () => {
        const r = await api("/api/ffgl", {action: "reload", instance: inst.id});
        if (!r.ok) menubar.dialog("Reload", r.error);
      };
      names.append(reload);
    }
    if (inst.pasted) {                    // a pasted Shadertoy shader (#404): its code, in the dialog it was pasted in
      const edit = Object.assign(document.createElement("button"), {className: "small", textContent: "Edit code…",
        title: "Open its code in the Paste Shadertoy shader dialog: Save compiles it and its boxes run it"});
      edit.onclick = () => menubar.editShaderCode(inst.id);
      names.append(edit);
    }
    const sends = Object.assign(document.createElement("div"), {className: "module"});
    if (inst.sends_over || inst.mapping || inst.receives_over || inst.full_screen || inst.media || inst.ptz || inst.countdown || inst.text_plus) names.append(sends);
    if ((state.projectors || []).some(l => l.id === inst.id)) names.append(projectorList.card(inst.id));   // a Mapping's or Combine's (#967)
    let fitBtn = null;                  // a projector window scaling the Mapping to its screen (#346)
    if (inst.module === "mapping" && ["width", "height"].every(id => inst.params.some(p => p.id === id))) {
      fitBtn = Object.assign(document.createElement("button"), {className: "small", textContent: "Use the screen's size",
        hidden: true, title: "Set Width and Height to the size of the screen it is on, so the picture isn't scaled to fit it or shown with "
                             + "black bars. With Fit to a surface off, the viewport takes the screen's shape too"});
      fitBtn.onclick = () => {
        const fit = JSON.parse(fitBtn.dataset.fit || "null");
        if (fit) projectorList.takeSize(inst.id, fit);
      };
      names.append(fitBtn);
    }
    const tally = Object.assign(document.createElement("div"), {className: "tally"});   // on air, previewed or idle (#396)
    names.append(tally);
    let bypassBtn = null;               // Bypass where it can't be missed (#397): the BYPASS row below stays too
    if (inst.params.some(p => p.id === CFG.bypass)) {
      bypassBtn = Object.assign(document.createElement("button"), {className: "bypass-toggle", textContent: "Bypass",
        title: "Bypass: the module does no work and passes its main input on (B toggles the boxes selected in the node graph)"});
      bypassBtn.onclick = () => send(paramAddress(inst.id, CFG.bypass),
                                     bypassBtn.classList.contains("on") ? 0 : 1);
      names.append(bypassBtn);
    }
    const bypassNote = Object.assign(document.createElement("div"), {className: "bypass-note", hidden: true,
      textContent: "Bypassed: changes show when it's back on"});                // #397
    names.append(pinButton(inst.id));
    head.append(thumb, names);
    const err = document.createElement("div"); err.className = "error";
    box.append(head, bypassNote, err);
    const u = updaters[inst.id] = {id: inst.id, err, sends, title: names.firstChild, box, tally, bypassBtn, bypassNote, fitBtn,
                                   short: shortUpdate, built: false, parked: null, rows: {}, rowEls: {}, triggers: [],
                                   drawn: null, shared: null, touched: 0, height: 0, guess: 0, measured: false};
    // a click, a key or a field left in it: its card is drawn in full for a moment (TOUCHED_MS), as
    // every card was each poll, so a control's own holds (a focused field isn't moved) end as they did
    for (const t of ["pointerdown", "pointerup", "keydown", "input", "change", "focusout"])
      box.addEventListener(t, () => { u.touched = performance.now(); }, true);
    cards.unbuilt(u, inst);
    root.append(box);
  }
  groupUpdaters = {};
  for (const g of (state.graph && state.graph.groups) || []) root.append(groupPanel(state, g));
  cards.restart();
}

// An instance's card's body, under its header: its Presets, buses, grid, layers, parameter rows and
// Measurements. Built only while the card is on screen (or near it) and open, or its box is selected
// (cards, #580).
function buildBody(inst, u) {
  const box = u.box;
  const presets = presetRow(inst);
  box.append(presets.row);
  presets.row.append(valuesButton(inst));
  if (inst.params.some(p => p.type === "float" && !p.hidden)) presets.row.append(rangeButton(box, inst.id));
  const isRouter = isBusRouter(inst);
  const buses = isRouter ? routerBuses(inst) : null;
  if (buses) box.append(buses.el);
  if (isRouter) box.append(routerButtons(inst));
  const rows = {}, rowEls = {};
  const groups = {};
  const grid = inst.matrix ? matrixGrid(inst) : null;
  const crosspoints = new Set(inst.matrix ? inst.matrix.outputs.map(o => o.id) : []);
  if (grid) box.append(grid.el);
  const ptz = inst.ptz ? ptzRow(inst) : null;
  if (ptz) box.append(ptz.el);
  const transport = inst.media ? mediaBar(inst) : null;
  const layers = inst.layers ? layersList(inst, rows) : null;
  if (layers) box.append(layers.el);
  for (const p of inst.params) {
    if (crosspoints.has(p.id)) { rows[p.id] = () => {}; continue; }     // the grid shows them
    if (layers && rows[p.id]) continue;                     // the layer list shows them
    if (p.hidden) { rows[p.id] = () => {}; continue; }      // a plugin hid it: still saved and controlled
    if (buses && CFG.router.buses.includes(p.id)) { rows[p.id] = () => {}; continue; }   // its input buttons set it; a slider slipped (#403); OSC still takes it
    const g = p.group || "Other";
    if (!groups[g]) {
      groups[g] = document.createElement("div"); groups[g].className = g === "Bypass" ? "group group-bypass" : "group";
      groups[g].append(Object.assign(document.createElement("h3"), {textContent: g}));
      box.append(groups[g]);
    }
    if (transport && transport.rows[p.id]) {                // its transport bar stands for it (#904)
      if (!transport.el.parentNode) groups[g].append(transport.el);
      rows[p.id] = transport.rows[p.id];
      continue;
    }
    const [row, update] = control(inst, p);
    row.addEventListener("contextmenu", e => controlMenu(e, inst, p));     // where it shows
    if (CFG.midi_learn.types.includes(p.type)) {
      row.classList.add("learnable");
      row.append(midiLearn(CFG.control.param.replace("{instance}", inst.id).replace("{param}", p.id)));
    }
    groups[g].append(row);
    rowEls[p.id] = row;
    rows[p.id] = !p.shown_by ? update : q => {      // shown only while its toggle is on (a Matrix's Take), or its choice is one of some
      setHidden(row, !shownBy(inst, p.shown_by));
      update(q);
    };
  }
  const measures = measuresGroup();
  box.append(measures.el);
  Object.assign(u, {built: true, rows, rowEls, presets, grid, ptz, transport, layers, buses, measures,
                    triggers: [...box.querySelectorAll("button[data-trigger]")]});    // its Fire and Take buttons, for showTally
  u.hits = null;                            // its rows are new: foldCards marks the filter's (showHits)
}

