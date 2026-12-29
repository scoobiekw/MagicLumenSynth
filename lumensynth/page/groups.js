// ---------------------------------------------------------------- Groups' panels (groups.py)
// A Group's panel: its name (double-click to rename) and its Controls, each its inner parameter's
// own row under the Control's name, so moving either moves both (double-click the name to rename
// the Control; right-click > untick Show in Group controls), MIDI-learnable at the Group's own address. In an
// instance's panel, right-click a parameter of a box inside a Group > Show in Group controls to add one.
let groupUpdaters = {};
function groupEdit(edits) {
  api("/api/edit", {edits}).then(r => { if (!r.ok) menubar.dialog("Group", r.error || "That edit can't apply"); });
}
// Right-click a parameter: where it shows, each a tick that says the place (the Perform view, its Group's
// controls, the controller's pages, the Source panel), then its settings to copy and its OSC address.
function controlMenu(e, inst, p) {
  const g = ((STATE && STATE.graph && STATE.graph.groups) || []).find(g => g.members.includes(inst.id));
  e.preventDefault();
  const pair = parameterItems(inst, p);
  const c = g && g.controls.find(c => c.param[0] === inst.id && c.param[1] === p.id);
  menubar.popup([performItem(inst.id, p.id), ...pairItem(inst), ...(g ? [groupItem(g, c, [inst.id, p.id])] : []),
                 controllerItem({param: [inst.id, p.id]}, !(inst.off_controller || []).includes(p.id), g), markItem(inst, p.id),
                 {separator: true}, ...pair, copyAddressItem(inst.id, p.id)], e.clientX, e.clientY);
}
function groupItem(g, c, param) {           // whether the parameter is one of its Group's Controls (`c`)
  return {label: `Show in Group controls (${g.name})`, checked: !!c,
          title: "In the Group's own panel here, and on the Group's page on the controller, under a name of its own. Unticking it forgets that name",
          fn: () => groupEdit([c ? {op: "remove_from_group", id: g.id, control: c.id} : {op: "show_on_group", param}])};
}
const paramAddress = (iid, pid) => CFG.control.param.replace("{instance}", iid).replace("{param}", pid);
function performEdit(edits) {
  api("/api/edit", {edits}).then(r => { if (!r.ok) menubar.dialog("Perform view", r.error || "That edit can't apply"); });
}
function performItem(iid, pid) {            // in the Perform view or not (#403)
  const picked = ((STATE && STATE.perform) || []).some(x => x.param[0] === iid && x.param[1] === pid);
  return {label: "Show in Perform view", checked: picked,
          title: "In the Perform pane here, and among the controller's Perform controls",
          fn: () => performEdit([{op: picked ? "remove_from_perform" : "show_in_perform", param: [iid, pid]}])};
}
function markItem(inst, pid) {             // its Performance mark (#552): not the Perform view; undoable
  const marked = (inst.performance || []).includes(pid);
  return {label: "Show on Source panel", checked: marked,
          title: "A fader for it on the controller's Source panel, while the tab open there plays this source. For the few parameters you play live",
          fn: () => api("/api/edit", {edits: [{op: "mark_for_performance", param: [inst.id, pid], marked: !marked}]})
            .then(r => { if (!r.ok) menubar.dialog("Show on Source panel", r.error || "That edit can't apply"); })};
}
function controllerItem(what, shown, group) {     // whether the controller layout shows it (#835; controller_flag.py): a parameter's, or a Group's Control's
  return {label: "Allow on controller", checked: shown,
          title: "Unticked, the web controller and TouchOSC leave it out. Ticked, it shows where something puts it: the Perform view, the Source panel or "
            + (group ? "its Group's page, which shows its Group controls" : "a Group's page. This box is in no Group, so it has no page of its own"),
          fn: () => api("/api/edit", {edits: [{op: "on_controller", ...what, shown: !shown}]})
            .then(r => { if (!r.ok) menubar.dialog("Allow on controller", r.error || "That edit can't apply"); })};
}
function pairItem(inst) {                  // its Take and Bypass at once, for the show (#403)
  const picked = new Set(((STATE && STATE.perform) || []).filter(x => x.param[0] === inst.id).map(x => x.param[1]));
  const want = [...inst.params.filter(q => q.type === "trigger" && (inst.pending || q.id === "take")).map(q => q.id),
                ...(inst.params.some(q => q.id === CFG.bypass) ? [CFG.bypass] : [])].filter(pid => !picked.has(pid));
  if (want.length < 2) return [];
  return [{label: "Show Take and Bypass in Perform view",
           fn: () => performEdit(want.map(pid => ({op: "show_in_perform", param: [inst.id, pid]})))}];
}
function copyAddressItem(iid, pid) {        // for TouchOSC, Chataigne or any OSC controller (#398)
  const address = paramAddress(iid, pid);
  return {label: `Copy OSC address (${address})`, fn: () => copyText(address)};
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (err) { /* below */ }
  const t = Object.assign(document.createElement("textarea"), {value: text});   // older webviews
  Object.assign(t.style, {position: "fixed", left: "-9999px"});
  document.body.append(t); t.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
  t.remove();
  return ok;
}

// Help > OSC addresses (#398): this patch's own addresses, one row each with what it sets and a
// Copy button, then the host's general ones; the search keeps the rows whose text has every word.
function oscHelp() {
  const rows = [];
  for (const inst of (STATE && STATE.instances) || []) {
    for (const p of inst.params || []) {
      const what = `${inst.name} · ${p.name || p.id.replace(/_/g, " ")}`;
      const kind = p.type === "trigger" ? "trigger: any message" : p.type === "choice" ? (p.choices || []).join(" | ")
        : p.type === "float" && p.range ? `${p.range[0]}..${p.range[1]} (or /norm 0..1)` : p.type;
      rows.push([paramAddress(inst.id, p.id), `${what}: ${kind}`]);
      if (p.type === "trigger" && inst.pending)       // a Take: armed while it waits (#395)
        rows.push([paramAddress(inst.id, p.id) + "/pending", `${what}: 1 while it waits, 0 once it lands (feedback only)`]);
    }
    if (inst.tally) rows.push([paramAddress(inst.id, "tally"), `${inst.name}: on_air | previewed | idle (feedback only)`]);
  }
  for (const line of CFG.addresses || []) {
    const [address, ...rest] = line.split(/\s{2,}/);
    rows.push([address, rest.join(" ")]);
  }
  const box = Object.assign(document.createElement("div"), {className: "osc-help"});
  const search = Object.assign(document.createElement("input"), {type: "search", placeholder: "Search: an instance, a parameter, an address",
    id: "oscSearch"});
  const table = document.createElement("table");
  for (const [address, what] of rows) {
    const tr = table.insertRow();
    tr.dataset.text = `${address} ${what}`.toLowerCase();
    tr.insertCell().append(Object.assign(document.createElement("code"), {textContent: address}));
    tr.insertCell().textContent = what;
    const copy = Object.assign(document.createElement("button"), {className: "small", textContent: "Copy", type: "button"});
    copy.onclick = async () => { copy.textContent = (await copyText(address)) ? "Copied" : "Can't copy"; };
    tr.insertCell().append(copy);
  }
  search.oninput = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    for (const tr of table.rows) tr.hidden = !words.every(w => tr.dataset.text.includes(w));
  };
  box.append(search, table);
  setTimeout(() => search.focus());
  return box;
}

// The Perform view (#403, perform.py): the parameters picked for the show (right-click one >
// Show in Perform view), from any box, set large in the order they were picked. Each row is the
// parameter itself (its address, MIDI map and tally are its box's); right-click a row to move it
// or take it out. The pane joins the layout with the first pick and goes with the last.
const performPane = (() => {
  let box = null, list, sig = "", rows = [];
  function build() {
    box = Object.assign(document.createElement("div"), {className: "box", id: "perform"});
    box.append(Object.assign(document.createElement("h2"), {textContent: "Perform"}));
    list = document.createElement("div");
    box.append(list);
    $("parked").append(box);                // a pane: tiles places it
  }
  function menu(e, entry, i, n, inst, p) {
    e.preventDefault();
    const [iid, pid] = entry.param;
    const move = to => performEdit([{op: "move_in_perform", param: entry.param, to}]);
    menubar.popup([...(i > 0 ? [{label: "Move up", fn: () => move(i - 1)}] : []),
                   ...(i < n - 1 ? [{label: "Move down", fn: () => move(i + 1)}] : []),
                   performItem(iid, pid), ...parameterItems(inst, p), copyAddressItem(iid, pid)], e.clientX, e.clientY);
  }
  function rebuild(s) {
    rows = [];
    list.replaceChildren();
    const entries = s.perform || [];
    entries.forEach((entry, i) => {
      const inst = s.instances.find(x => x.id === entry.param[0]);
      const p = inst && inst.params.find(q => q.id === entry.param[1]);
      if (!p) return;
      const plain = p.id.replace(/_/g, " ");
      const [ctl, update] = control(inst, {...p, name: entry.name || p.name || plain[0].toUpperCase() + plain.slice(1)});
      const row = Object.assign(document.createElement("div"), {className: "perform-row"});
      const who = Object.assign(document.createElement("div"), {className: "who", textContent: inst.name,
        title: `${paramAddress(inst.id, p.id)}: right-click to move or remove`});
      row.append(who, ctl);
      if (CFG.midi_learn.types.includes(p.type)) row.append(midiLearn(paramAddress(inst.id, p.id)));
      row.addEventListener("contextmenu", e => menu(e, entry, i, entries.length, inst, p));
      list.append(row);
      rows.push({row, update, param: entry.param});
    });
    if (!rows.length) list.append(Object.assign(document.createElement("div"), {className: "module",
      textContent: "Right-click a parameter in the Parameters pane, then Show in Perform view"}));
  }
  function update(s) {
    if (!box) build();
    const want = JSON.stringify([s.perform || [], (s.perform || []).map(e => {
      const inst = s.instances.find(x => x.id === e.param[0]); return inst ? inst.module : "";
    })]);
    if (want !== sig) { sig = want; rebuild(s); }
    for (const r of rows) {
      const inst = s.instances.find(x => x.id === r.param[0]);
      const p = inst && inst.params.find(q => q.id === r.param[1]);
      if (!p) continue;
      r.update(p);
      showTallyClass(r.row, inst);
      for (const b of r.row.querySelectorAll("button[data-trigger]")) {   // an armed Take, as in its panel
        const armed = (inst.pending || []).includes(b.dataset.trigger);
        b.classList.toggle("armed", armed);
        setText(b, armed ? `${b.dataset.label}: armed` : b.dataset.label);
      }
    }
  }
  return {update};
})();
function renameControl(label, gid, cid) {   // as renamePanel, for a Control's name
  const input = Object.assign(document.createElement("input"), {type: "text", className: "rename", value: label.textContent,
    title: "Its id stays its OSC address"});
  let closed = false;
  const close = () => { if (closed) return; closed = true; input.remove(); label.hidden = false; };
  input.onkeydown = e => {
    e.stopPropagation();
    if (e.key === "Enter") {
      const name = input.value.trim(); close();
      if (name && name !== label.textContent) groupEdit([{op: "rename_control", id: gid, control: cid, name}]);
    } else if (e.key === "Escape") close();
  };
  input.onblur = close;
  label.hidden = true; label.after(input);
  input.focus(); input.select();
}
function groupPanel(state, g) {
  const box = Object.assign(document.createElement("div"), {className: "box instance group-panel"});
  box.dataset.id = g.id;
  const head = document.createElement("div"); head.className = "head";
  const thumb = Object.assign(document.createElement("img"), {className: "thumb", alt: g.name});
  if (g.thumb) previewers.push(previewLoop(thumb, g.thumb));
  const names = document.createElement("div");
  names.innerHTML = `<div class="title"></div><div class="module"></div>`;
  names.firstChild.textContent = g.name;
  names.firstChild.title = `${g.name}: double-click to rename`;
  names.firstChild.ondblclick = () => renamePanel(names.firstChild, g.id);
  const [short, shortUpdate] = shortLabelField(g.id);
  names.firstChild.after(short);
  shortUpdate(g);
  names.lastChild.textContent = `Group - ${g.id} - ${g.members.length} box${g.members.length === 1 ? "" : "es"}`;
  head.append(thumb, names);
  const group = Object.assign(document.createElement("div"), {className: "group"});
  group.append(Object.assign(document.createElement("h3"), {textContent: "Controls"}));
  if (g.controls.length) group.firstChild.append(" ", rangeButton(box, g.id));
  box.append(head, group);
  if (!g.controls.length)
    group.append(Object.assign(document.createElement("div"), {className: "module",
      textContent: "None yet: right-click a parameter of a box inside the Group, then Show in Group controls"}));
  const rows = {};
  for (const c of g.controls) {
    const inst = state.instances.find(i => i.id === c.param[0]);
    const p = inst && inst.params.find(q => q.id === c.param[1]);
    if (!p) continue;
    const [row, update] = control(inst, {...p, name: c.name});
    const label = row.querySelector(".label");
    label.title = `${c.address} (${inst.name}: ${p.name || p.id.replace(/_/g, " ")}): double-click to rename`;
    label.ondblclick = () => renameControl(label, g.id, c.id);
    row.addEventListener("contextmenu", e => {
      e.preventDefault();
      const pair = parameterItems(inst, p);
      menubar.popup([groupItem(g, c, c.param),
                     controllerItem({id: g.id, control: c.id}, ((((STATE && STATE.graph && STATE.graph.groups) || []).find(x => x.id === g.id) || g)
                       .controls.find(x => x.id === c.id) || c).on_controller, g), ...(pair.length ? [{separator: true}] : []), ...pair],
                    e.clientX, e.clientY);
    });
    if (CFG.midi_learn.types.includes(p.type)) { row.classList.add("learnable"); row.append(midiLearn(c.address)); }
    group.append(row);
    rows[c.id] = {update, param: c.param, row};
  }
  const u = groupUpdaters[g.id] = {rows, box, title: names.firstChild, short: shortUpdate, touched: 0,
                                   rowEls: Object.fromEntries(Object.entries(rows).map(([id, r]) => [id, r.row]))};
  for (const t of ["pointerdown", "pointerup", "keydown", "input", "change", "focusout"])     // as an instance's card
    box.addEventListener(t, () => { u.touched = performance.now(); }, true);
  return box;
}
// A Group's Control of a PTZ parameter shows as it does in its box's panel: NDI In's are hidden
// for a source that doesn't take PTZ (ndi_ptz.py), and either kind is marked not supported where
// the camera can't do it (ptz.py, ndi_ptz.py).
function ptzControlRow(row, inst, id) {
  const ndi = inst.ndi_ptz, ptz = inst.ptz;
  if (ndi && ndi.params.includes(id)) setHidden(row, !ndi.supported);
  const unsupported = (ndi && ndi.unsupported) || (ptz && ptz.unsupported) || [];
  if (ndi || ptz) row.classList.toggle("unsupported", unsupported.includes(id));
}
function updateGroupPanels(s) {
  const byId = new Map(s.instances.map(i => [i.id, i]));
  for (const g of (s.graph && s.graph.groups) || []) {
    const u = groupUpdaters[g.id];
    if (!u) continue;
    if (u.title.textContent !== g.name) { u.title.textContent = g.name; u.title.title = `${g.name}: double-click to rename`; }
    u.short(g);
    const touched = performance.now() - u.touched < TOUCHED_MS;
    for (const r of Object.values(u.rows)) {
      const inst = byId.get(r.param[0]);
      if (!touched && sameEntry(r.drawn, inst)) continue;      // its instance unchanged (#580)
      r.drawn = inst;
      const p = inst && inst.params.find(q => q.id === r.param[1]);
      if (p) r.update(p);
      if (p) ptzControlRow(r.row, inst, p.id);
    }
  }
}

