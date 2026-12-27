// ---------------------------------------------------------------- Group library (#244)
// The Group library (group_library.py: the settings folder's Groups folder, and the Groups that
// ship with the host). The pane lists them, a folder's together; drag one onto the node graph (its
// canvas, a wire or an input port) or choose one and Add it. File > Import Group… and Export Group
// read and write a Group file (the app window's file dialogs; a browser's file picker and download).
const GROUP_DRAG = "text/x-group";
const MODULE_DRAG = "text/x-module";        // a module's id, dragged from the Shader manager (#472)
// Swap (swap.py, #246): a Group's inside becomes a library Group's; it keeps its id, name and the
// wires on its ports, so its Controls' addresses and MIDI maps keep working. One undo step. From a
// controller it is a cue; made here it is an edit, so the edit lock (edit_lock.py) stops it.
const swapGroup = async (gid, name) => {
  const why = STATE && STATE.edit_lock && STATE.edit_lock.why;
  return why ? {ok: false, error: why} : send(CFG.control.swap.replace("{instance}", gid), name);
};
// Save chain to library (a Bus router input's right-click): the chain upstream of the input is
// grouped, unless a Group already feeds it, and saved to the Group library (one undo step).
async function saveChain(router, port) {
  const name = prompt("Save the chain on this input to the Group library as:", "");
  if (name === null || !name.trim()) return null;
  return send(CFG.control.look_save.replace("{instance}", router), port, name.trim());
}
function pickTextFile() {                   // a browser's file picker: the file's text
  return new Promise(resolve => {
    const input = Object.assign(document.createElement("input"), {type: "file", accept: ".json,application/json"});
    input.onchange = () => { const f = input.files && input.files[0]; f ? f.text().then(resolve) : resolve(null); };
    input.click();
  });
}
async function importGroupFile() {          // {"ok", "name"...}, {"ok": false, ...}, or null (cancelled)
  const win = window.pywebview && window.pywebview.api;
  let text = null;
  if (win && win.open_group_file) {
    const r = await win.open_group_file();
    if (!r || !r.ok) return r;
    text = r.text;
  } else text = await pickTextFile();
  if (text == null) return null;
  let r = await api("/api/groups", {action: "import", text});
  if (r.ok === false && r.exists) {
    const name = prompt(`There is a Group called "${r.exists}" in the library already. Keep the same name to replace it, or give another:`, r.exists);
    if (name === null || !name.trim()) return null;
    r = await api("/api/groups", {action: "import", text, name, replace: name.trim().toLowerCase() === r.exists.toLowerCase()});
  }
  return r;
}
async function exportGroupFile(name) {
  const r = await api("/api/groups", {action: "export", name});
  if (!r.ok) return r;
  const win = window.pywebview && window.pywebview.api;
  if (win && win.save_group_file) return (await win.save_group_file(r.file, r.text)) || {ok: true};
  const a = Object.assign(document.createElement("a"), {download: r.file,
    href: URL.createObjectURL(new Blob([r.text], {type: "application/json"}))});
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  return {ok: true};
}
const groupLibraryPanel = (() => {
  let box = null, list, add, exp, del, msg, onto, swap, learn, shown = "", chosen = null, groups = [], placed = "";
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const say = t => { msg.textContent = t || ""; };
  function build() {
    box = el("div", {className: "box", id: "groups"});
    box.append(el("h2", {textContent: "Group library"}));
    list = el("div", {className: "grouplist", title: "Drag a Group onto the node graph: its canvas, a wire or an input port"});
    add = el("button", {textContent: "Add", title: "Add the chosen Group to the node graph"});
    add.onclick = () => { if (chosen && window.graphPlaceGroup) window.graphPlaceGroup(chosen); };
    exp = el("button", {textContent: "Export…", title: "The chosen Group as a file, to take to another computer"});
    exp.onclick = async () => { if (chosen) { const r = await exportGroupFile(chosen); say(r && r.ok === false ? r.error : ""); } };
    const imp = el("button", {textContent: "Import…", title: "A Group file into the library"});
    imp.onclick = async () => {
      const r = await importGroupFile();
      if (r) say(r.ok ? `Imported ${r.name}` : r.exists ? `There is a Group called "${r.exists}" already` : r.error);
      if (r && r.ok) chosen = r.name;
    };
    del = el("button", {className: "small", textContent: "Delete", title: "Remove the chosen Group of yours from the library"});
    del.onclick = async () => {
      if (!chosen || !confirm(`Remove "${chosen}" from the Group library? Its file is deleted.`)) return;
      const r = await api("/api/groups", {action: "delete", name: chosen});
      say(r.ok ? "" : r.error);
    };
    const bar = el("div", {className: "presets"});
    bar.append(add, exp, imp, del);
    onto = el("select", {title: "A Group in the patch, whose inside Swap replaces"});
    swap = el("button", {textContent: "Swap", title: "Swap the Group's inside for the chosen library Group: it keeps "
      + "its name, its wires and its Controls' addresses (or drag a library Group onto a Group's box)"});
    swap.onclick = async () => { if (chosen && onto.value) { const r = await swapGroup(onto.value, chosen); say(r.ok ? "" : r.error); } };
    learn = el("button", {className: "small swap-learn", textContent: "MIDI"});     // hidden with the others
    learn.onclick = () => {
      if (!chosen || !onto.value) return;
      const learning = learn.classList.contains("learning");
      api("/api/midi/learn", learning ? {address: null} : {address: swapAddress(), args: [chosen]});
    };
    const row = el("div", {className: "presets"});
    row.append(el("span", {className: "unit", textContent: "onto"}), onto, swap, learn);
    msg = el("div", {className: "msg"});
    box.append(list, bar, row, msg);
    $("parked").append(box);                // a pane: tiles places it
  }
  function fill() {
    list.textContent = "";
    const key = g => [g.folder.join("/").toLowerCase(), g.label.toLowerCase()];
    const sorted = groups.slice().sort((a, b) => key(a)[0].localeCompare(key(b)[0]) || key(a)[1].localeCompare(key(b)[1]));
    let folder = "";
    for (const g of sorted) {
      const f = g.folder.join("/");
      if (f && f !== folder) list.append(el("div", {className: "folder", textContent: f}));
      folder = f;
      const chip = el("button", {className: "chip" + (g.name === chosen ? " on" : ""), textContent: g.label, draggable: true,
        title: `${g.description || g.name}${g.builtin ? " (built in)" : g.look ? " (a Look)" : ""}: drag it onto the node graph, a wire or an input port`});
      chip.onclick = () => { chosen = g.name; fill(); buttons(); };
      chip.ondragstart = e => { e.dataTransfer.setData(GROUP_DRAG, g.name); e.dataTransfer.effectAllowed = "copyMove"; };   // copyMove: Shift (a move) still drops (#717)
      list.append(chip);
    }
    if (!sorted.length) list.append(el("span", {className: "msg", textContent: "No Groups yet: right-click a Group in the node graph > Save to Group library"}));
  }
  const swapAddress = () => CFG.control.swap.replace("{instance}", onto.value);
  function buttons(s) {
    const g = groups.find(g => g.name === chosen);
    add.disabled = exp.disabled = !g;
    del.disabled = !g || g.builtin;
    swap.disabled = !g || !onto.value;
    const midi = (s || STATE || {}).midi || {}, key = onto.value ? swapAddress().toLowerCase() : "";
    const args = JSON.stringify([chosen]);
    const learning = !!key && midi.learning === key && JSON.stringify(midi.learning_args || []) === args;
    const all = !key ? [] : (midi.mappings || []).filter(m => m.target === key && JSON.stringify(m.args || []) === args);
    learn.disabled = swap.disabled && !learning;
    learn.classList.toggle("learning", learning);
    learn.textContent = learning ? "…" : all.length ? all.map(controlName).join(" · ") : "MIDI";
    learn.title = learning ? "Press a note or button on your MIDI controller, or push a DMX fader past half (click or Esc to stop)"
                           : "MIDI learn: a note or button (or a DMX fader) that swaps this library Group onto this Group";
  }
  function update(s) {
    if (!box) build();
    const sig = JSON.stringify(s.group_library || []);
    if (sig !== shown) {
      shown = sig;
      groups = s.group_library || [];
      if (chosen && !groups.some(g => g.name.toLowerCase() === chosen.toLowerCase())) chosen = null;
      else if (chosen) chosen = groups.find(g => g.name.toLowerCase() === chosen.toLowerCase()).name;
      fill();
    }
    const inPatch = ((s.graph || {}).groups || []).map(g => [g.id, g.name]);
    if (JSON.stringify(inPatch) !== placed) {   // the Groups Swap can act on
      placed = JSON.stringify(inPatch);
      const keep = onto.value;
      onto.textContent = "";
      for (const [id, name] of inPatch) onto.append(new Option(`${name} (${id})`, id));
      if (inPatch.some(([id]) => id === keep)) onto.value = keep;
    }
    buttons(s);
  }
  return {update};
})();
