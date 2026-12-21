// ---------------------------------------------------------------- the Shader manager (#472)
// A pane (layout "shaders", hidden until File > Shader manager… shows it) listing what the Shaders
// folder holds, and the FFGL folders added by hand, by kind and folder (GET /api/shaders:
// shader_manager.py), searched by name, credit and category. Only the rows in view are drawn,
// so thousands stay quick. Add (or a double-click, or Enter) places the chosen one in the middle
// of the node graph's view; dragging a row onto the graph places it there, or onto the wire it
// is dropped on. Hide / Show and Favourite / Unfavourite (#473) mark the rows picked (a click picks
// one; Ctrl adds or takes one away, Shift picks the run from the last one clicked) in the Shaders
// folder's library.json (POST /api/shader_marks): hidden ones leave the add menu and its search,
// favourites have a ★ and the add menu's ★ Favourites. Show hidden lists the hidden ones, dimmed.
// Sort into folders (#478): drag the rows picked onto a folder's heading of their kind, or Move to…,
// to move them there with their companions (POST /api/shader_sort: shader_sort.py); a heading clicked
// is the folder that New folder makes one in and Rename folder and Remove folder (empty ones only)
// change. Empty folders are listed too (GET /api/shaders' "folders"), but while searching or on Last import. Shaders
// themselves are never renamed: a module's id comes from its name (docs/adr/0012).
// Last import (#479), offered once an import has brought some in, lists only what the last import
// brought in (the Shaders folder's library.json), until the next one: the Scan and Import dialog's Review
// in Shader manager opens the pane with it on (review).
// Thumbnails (#474): the rows in view are asked for (POST /api/shader_thumbs: shader_thumbs.py), and
// asked again while some aren't rendered yet; the frame thread renders one a frame, none while an
// Output is on air. A row shows a placeholder until its thumbnail is there (or where it has none:
// it doesn't compile, or isn't a file on disk).
// Delete (#477) sends the rows picked to the recycle bin with their companions (POST /api/shader_delete:
// shader_delete.py), after one confirmation listing what goes and what uses each (Used by); the
// host refuses, with the reason, a plugin loaded or in the running patch and anything outside the
// Shaders folder. Undo is the recycle bin's Restore.
// Used by (#476) in the details: the saved patches, Groups and Presets that use the chosen one, and
// the running patch (GET /api/used_by), asked as it is chosen, as the pane opens, as the running
// patch's modules change, and every USED_AGAIN ms while it is shown (so saves are seen).
// Broken (#475), with its count: lists instead what the Shaders folder holds that can't be offered,
// each with why: files that don't parse, shaders that don't compile (from the thumbnails' errors),
// plugins that failed to load or are marked bad (Try again loads one again: POST /api/ffgl
// "retry", and rescans) and Shadowed files, naming the one offered instead (GET /api/shaders?broken=1).
// shaderPick: the ids picked after a click on `id` (order: the listed ids; anchor: the last one
// clicked; how: {add: Ctrl or Cmd, range: Shift})
function shaderPick(order, picked, anchor, id, how) {
  if (how.range && anchor !== null && order.includes(anchor)) {
    const [a, b] = [order.indexOf(anchor), order.indexOf(id)].sort((x, y) => x - y);
    const run = order.slice(a, b + 1);
    return new Set(how.add ? [...picked, ...run] : run);
  }
  if (how.add) {
    const next = new Set(picked);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  }
  return new Set([id]);
}
const shaderManagerPanel = (() => {
  const ROW = 22;                           // px a row of the list
  let box = null, find, count, list, inner, details, add, hide, star, showHidden, lastOnly, lastLabel, msg, rows = [], chosen = null;
  let trash;                                // Delete (#477)
  let moveTo, newFolder, renameFolder, removeFolder, folders = {}, folderAt = null, dragging = null, listFailed = false;   // #478: folderAt {kind, folder} clicked
  const SHADER_ROWS = "text/x-shader-rows"; // the rows dragged: {kind, ids}, dropped on a folder's heading
  let picked = new Set();                   // the ids picked (#473); chosen: the one last clicked, described and added
  let shown = null, sig = "", seen = null, asked = "", timer = null, busy = false, stale = false;   // stale: marked since the last look began
  let thumbs = {}, paused = false, thumbing = false, thumbAt = 0, inView = [];    // #474: id -> {key} | {error} | {none} | {} (not yet)
  const USED_AGAIN = 3000;                  // ms between asks of Used by while one is shown
  let used = null, usedAt = 0, usedAsking = false, usedAgain = false;   // used: {id, text, tip} for the one described
  let brokenOnly, brokenLabel, brokenItems = [], brokenChosen = null;    // #475: brokenChosen: the item described (brokenKey)
  const BROKEN_HEADS = {unread: "Doesn't parse", compile: "Doesn't compile", plugin: "Plugins that don't load", shadowed: "Shadowed"};
  const brokenKey = i => i.what + "\u0001" + i.file;
  let running = "", runningNow = "";        // the running patch's modules when Used by was last asked, and now
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  function build() {
    box = el("div", {className: "box", id: "shaders"});
    box.append(el("h2", {textContent: "Shader manager"}));
    const top = el("div", {className: "shader-find"});
    find = el("input", {type: "search", placeholder: "Search name, credit, category",
                        title: "Every word must be in its name, credit or categories"});
    find.oninput = () => { clearTimeout(timer); timer = setTimeout(look, 150); };
    count = el("span", {className: "unit"});
    showHidden = el("input", {type: "checkbox"});
    showHidden.onchange = () => look();
    const showLabel = el("label", {title: "List the hidden ones too, dimmed: the add menu still leaves them out"});
    showLabel.append(showHidden, " Show hidden");
    lastOnly = el("input", {type: "checkbox"});
    lastOnly.onchange = () => look();
    lastLabel = el("label", {hidden: true, title: "List only what the last File > Scan and Import brought in, until the next import"});
    lastLabel.append(lastOnly, " Last import");
    brokenOnly = el("input", {type: "checkbox"});
    brokenOnly.onchange = () => look();
    brokenLabel = el("label", {title: "List what can't be offered, with why: files that don't parse, shaders that don't compile, plugins that don't load, shadowed files"});
    brokenLabel.append(brokenOnly, " Broken");
    top.append(find, count, showLabel, lastLabel, brokenLabel);
    const body = el("div", {className: "shader-body"});
    list = el("div", {className: "shader-list", tabIndex: 0,
                      title: "Double-click (or Add) to add it to the node graph, or drag it onto the graph or a wire"});
    inner = el("div", {className: "shader-rows"});
    list.append(inner);
    list.onscroll = draw;
    list.onkeydown = e => {
      const items = rows.filter(r => r.entry), at = items.findIndex(r => r.entry.id === chosen);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const next = items[Math.max(0, Math.min(items.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))];
        if (next) choose(next.entry.id, true);
      } else if (e.key === "Enter" && chosen && picked.has(chosen)) { e.preventDefault(); place(chosen); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        e.preventDefault(); picked = new Set(items.map(r => r.entry.id)); marked();
      }
    };
    details = el("div", {className: "shader-details"});
    body.append(list, details);
    add = el("button", {textContent: "Add", title: "Add the chosen one to the middle of the node graph's view"});
    add.onclick = () => { if (chosen && picked.has(chosen)) place(chosen); };
    hide = el("button", {textContent: "Hide"});
    hide.onclick = () => mark("hidden");
    star = el("button", {textContent: "Favourite"});
    star.onclick = () => mark("favourite");
    trash = el("button", {textContent: "Delete"});
    trash.onclick = remove;
    moveTo = el("button", {textContent: "Move to…"});
    moveTo.onclick = () => { const r = moveTo.getBoundingClientRect(); moveMenu(r.left, r.bottom); };
    newFolder = el("button", {textContent: "New folder"});
    newFolder.onclick = makeFolder;
    renameFolder = el("button", {textContent: "Rename folder"});
    renameFolder.onclick = () => changeFolder("rename");
    removeFolder = el("button", {textContent: "Remove folder"});
    removeFolder.onclick = () => changeFolder("remove");
    msg = el("div", {className: "msg"});
    const bar = el("div", {className: "presets"});
    bar.append(add, hide, star, trash, moveTo, newFolder, renameFolder, removeFolder);
    box.append(top, body, bar, msg);
    new ResizeObserver(draw).observe(list);
    $("parked").append(box);                // a pane: tiles places it
  }
  async function place(id) {
    msg.textContent = "";
    if (!window.graphAddModule) return;
    const r = await window.graphAddModule(id);
    if (r && r.ok === false) msg.textContent = r.error || "Can't add it";
  }
  const pickedEntries = () => (shown || []).filter(e => picked.has(e.id));
  // Hide / Show (what: "hidden") or Favourite / Unfavourite ("favourite") the rows picked: Show and
  // Unfavourite when every one picked has that mark already
  async function mark(what) {
    const these = pickedEntries();
    if (!these.length) return;
    const on = !these.every(e => e[what]);
    let r;
    try { r = await api("/api/shader_marks", {ids: these.map(e => e.id), [what]: on}); }
    catch (err) { r = {ok: false, error: err.message}; }
    msg.textContent = r.ok ? "" : r.error || "Couldn't mark them";
    look(true);
  }
  // Delete the rows picked (#477): the host says what would go, and what uses each, for one
  // confirmation, or why it refuses
  async function remove() {
    const these = pickedEntries();
    if (!these.length) return;
    const ids = these.map(e => e.id), post = async body => {
      try { return await api("/api/shader_delete", body); }
      catch (err) { return {ok: false, error: err.message}; }
    };
    const asked = await post({ids, dry: true});
    if (!asked.ok) { msg.textContent = asked.error || "Can't delete"; return; }
    const SHOWN = 12, name = id => (these.find(e => e.id === id) || {name: id}).name;
    const goes = asked.goes.slice(0, SHOWN).map(p => "  " + p.split(/[\\/]/).slice(-2).join("/"));
    if (asked.goes.length > SHOWN) goes.push(`  … and ${asked.goes.length - SHOWN} more`);
    const used = asked.used.map(u => `${name(u.id)}: ${u.warning || u.text}`);
    const text = `Delete ${these.length > 1 ? `these ${these.length}` : name(ids[0])} to the recycle bin?\n\n`
      + `Goes:\n${goes.join("\n")}\n\n${used.join("\n")}\n\n` + (asked.bin === false
        ? "The Shaders folder is on a drive with no recycle bin (a network share): this deletes for good."
        : `Restore in the recycle bin brings ${these.length > 1 ? "them" : "it"} back.`);
    if (!confirm(text)) return;
    const r = await post({ids});
    msg.textContent = r.ok ? "" : r.error || "Couldn't delete";
    look(true);
  }
  // #478: the rows picked that can move (on disk in the Shaders folder), if they are all of one kind
  function movable() {
    const these = pickedEntries().filter(e => e.file && !e.added);
    const kinds = new Set(these.map(e => e.kind));
    return these.length && kinds.size === 1 ? {kind: these[0].kind, ids: these.map(e => e.id)} : null;
  }
  async function sort(body) {
    let r;
    try { r = await api("/api/shader_sort", body); }
    catch (err) { r = {ok: false, error: err.message}; }
    msg.textContent = r.ok ? "" : r.error || "Couldn't";
    look(true);
    return r.ok;
  }
  const moveShaders = (kind, folder, ids) => sort({op: "move", ids, kind, to: folder});
  function moveMenu(x, y) {
    const m = movable();
    if (!m) return;
    const here = f => ({label: f.length ? f.join(" / ") : `${m.kind} (not in a folder)`, fn: () => moveShaders(m.kind, f, m.ids)});
    menubar.popup([here([]), ...(folders[m.kind] || []).map(here), {separator: true},
                   {label: "New folder…", fn: async () => {
                     const name = prompt(`A new folder in ${m.kind} to move ${m.ids.length > 1 ? "them" : "it"} into:`, "");
                     if (name && name.trim()) moveShaders(m.kind, [name.trim()], m.ids);
                   }}], x, y);
  }
  // where New folder makes one: in the heading clicked, else beside the one chosen
  function folderHere() {
    if (folderAt) return folderAt;
    const e = (shown || []).find(e => e.id === chosen && picked.has(e.id));
    return e && !e.added ? {kind: e.kind, folder: e.folder} : null;
  }
  async function makeFolder() {
    const at = folderHere();
    if (!at) return;
    const name = prompt(`New folder in ${[at.kind, ...at.folder].join(" / ")}:`, "");
    if (name && name.trim()) sort({op: "new", kind: at.kind, folder: [...at.folder, name.trim()]});
  }
  async function changeFolder(what) {
    if (!folderAt || !folderAt.folder.length) return;
    const {kind, folder} = folderAt;
    if (what === "rename") {
      const name = prompt("Rename the folder (its submenu in the add menu) to:", folder[folder.length - 1]);
      if (!name || !name.trim()) return;
      if (await sort({op: "rename", kind, folder, name: name.trim()})) folderAt = {kind, folder: [...folder.slice(0, -1), name.trim()]};
    } else if (await sort({op: "remove", kind, folder})) folderAt = null;
  }
  function folderButtons() {
    const m = movable(), at = folderHere(), named = folderAt && folderAt.folder.length;
    Object.assign(moveTo, {disabled: !m, title: m ? `Move ${m.ids.length > 1 ? `the ${m.ids.length} picked` : "it"} to another folder of ${m.kind}, with ${m.ids.length > 1 ? "their" : "its"} images (or drag onto a folder's heading)`
                                                  : "Pick shaders of one kind in the Shaders folder to move"});
    Object.assign(newFolder, {disabled: !at, title: at ? `Make a folder in ${[at.kind, ...at.folder].join(" / ")}: a submenu of the add menu` : "Click a heading, or choose a shader, to make a folder there"});
    Object.assign(renameFolder, {disabled: !named, title: named ? `Rename ${folderAt.folder.join(" / ")}: its submenu with it (the shaders keep their names)` : "Click a folder's heading to rename it"});
    Object.assign(removeFolder, {disabled: !named, title: named ? `Remove ${folderAt.folder.join(" / ")} if it is empty` : "Click a folder's heading to remove it (empty ones only)"});
  }
  const wanted = () => find.value.trim() + "\n" + showHidden.checked + "\n" + lastOnly.checked + "\n" + brokenOnly.checked + "\n" + sig;
  async function look(again) {
    if (again) stale = true;                // marked: the same search, asked again after any look under way
    if (busy) return;
    const q = find.value.trim(), want = wanted();
    busy = true; stale = false;
    try {
      let r;
      try { r = await (await fetch("/api/shaders?q=" + encodeURIComponent(q) + (showHidden.checked ? "&hidden=1" : "")
                                   + (lastOnly.checked ? "&last=1" : "") + (brokenOnly.checked ? "&broken=1" : ""))).json(); }
      catch (err) { r = {ok: false, error: "Couldn't list them: " + err.message}; }
      asked = want;                         // a failure isn't asked again until the search or the shaders change
      if (!r.ok) { msg.textContent = r.error || ""; listFailed = true; return; }
      if (listFailed) msg.textContent = "";  // a mark's or a sort's refusal stays until the next one
      listFailed = false;
      shown = r.shaders;
      folders = r.folders || {};
      lastLabel.hidden = !r.last_import && !lastOnly.checked;     // offered once an import has brought some in
      lastLabel.lastChild.textContent = ` Last import (${r.last_import})`;
      count.textContent = (q ? `${shown.length} of ${r.total}` : `${r.total}`) + (r.hidden && !showHidden.checked ? ` (${r.hidden} hidden)` : "");
      brokenLabel.lastChild.textContent = ` Broken (${r.broken || 0})`;
      brokenItems = r.broken_items || [];
      if (brokenOnly.checked) {             // the Broken list instead: none of the rows above is listed
        shown = [];
        count.textContent = q ? `${brokenItems.length} of ${r.broken}` : `${r.broken}`;
      }
      fill();
    } finally {
      busy = false;
      if (stale || wanted() !== asked) look();     // typed (or rescanned, or marked) meanwhile
    }
  }
  function fill() {                         // rows: a heading per kind and folder (empty ones too, but while searching), then its entries
    rows = [];
    if (brokenOnly.checked) return fillBroken();
    const searching = find.value.trim() !== "" || lastOnly.checked, key = f => f.map(p => p.toLowerCase()).join("\u0001");
    const kinds = [...new Set([...Object.keys(folders), ...shown.map(e => e.kind)])];
    for (const kind of kinds) {
      const these = shown.filter(e => e.kind === kind), at = new Map();
      for (const f of searching ? [] : folders[kind] || []) at.set(key(f), {folder: f, entries: []});
      for (const e of these) {              // a folder added in File > FFGL plugins: a heading of its own, not sorted here
        const k = (e.added ? "\u0002" : "") + key(e.folder);
        if (!at.has(k)) at.set(k, {folder: e.folder, entries: [], added: e.added});
        at.get(k).entries.push(e);
      }
      if (!at.size) continue;
      rows.push({head: kind, level: 0, kind, folder: []});
      for (const k of [...at.keys()].sort()) {
        const {folder, entries, added} = at.get(k);
        if (folder.length || added) rows.push({head: folder.join(" / ") || "(a folder added)", level: 1, kind, folder, added});
        for (const e of entries) rows.push({entry: e, level: folder.length ? 2 : 1});
      }
    }
    if (folderAt && !rows.some(r => r.head && !r.added && r.kind === folderAt.kind && key(r.folder) === key(folderAt.folder))) folderAt = null;
    if (!shown.some(e => e.id === chosen)) chosen = null;
    picked = new Set(shown.filter(e => picked.has(e.id)).map(e => e.id));
    inner.style.height = rows.length * ROW + "px";
    draw();
    describe();
  }
  function fillBroken() {                   // #475: a heading for each of the four, then its items
    for (const what of Object.keys(BROKEN_HEADS)) {
      const these = brokenItems.filter(i => i.what === what);
      if (!these.length) continue;
      rows.push({head: `${BROKEN_HEADS[what]} (${these.length})`, level: 0, broken: true});
      for (const i of these) rows.push({brokenItem: i, level: 1});
    }
    if (!brokenItems.some(i => brokenKey(i) === brokenChosen)) brokenChosen = null;
    chosen = null; picked = new Set(); folderAt = null;
    inner.style.height = rows.length * ROW + "px";
    draw();
    describe();
  }
  function brokenRow(r, row) {              // a row of the Broken list: a heading, or an item and why
    if (r.head) { row.textContent = r.head; return; }
    const i = r.brokenItem;
    row.classList.toggle("on", brokenKey(i) === brokenChosen);
    row.append(i.name, el("span", {className: "unit", textContent: ` ${i.kind ? i.kind + ": " : ""}${i.why.split("\n")[0]}`}));
    row.title = `${i.file}\n${i.why}`;
    row.onclick = () => { brokenChosen = brokenKey(i); draw(); describe(); };
  }
  function describeBroken() {
    const i = brokenItems.find(i => brokenKey(i) === brokenChosen);
    if (!i) return details.append(el("div", {className: "unit", textContent: "Choose one to see why it's broken"}));
    details.append(el("div", {className: "name", textContent: i.name}));
    const line = (label, text) => { if (text) { const d = el("div"); d.append(el("span", {className: "unit", textContent: label + " "}), text); details.append(d); } };
    line(BROKEN_HEADS[i.what], i.why);
    details.lastChild.style.whiteSpace = "pre-wrap";      // a compiler's error, line by line
    line("Kind", i.kind);
    line("Module", i.id);
    line("On disk", i.file);
    line("Offered instead", i.by);
    if (i.retry) {
      const again = el("button", {textContent: "Try again", title: "Load the plugin again (one marked bad is no longer skipped), and rescan"});
      again.onclick = () => retryPlugin(i.retry);
      details.append(again);
    }
  }
  async function retryPlugin(path) {        // Try again: forget the plugin's mark and rescan
    let r;
    try { r = await api("/api/ffgl", {action: "retry", path}); }
    catch (err) { r = {ok: false, error: err.message}; }
    msg.textContent = r.ok ? "" : r.error || "Couldn't try it again";
    look(true);
  }
  function draw() {
    if (!box || !inner) return;
    const first = Math.max(0, Math.floor(list.scrollTop / ROW) - 5);
    const last = Math.min(rows.length, Math.ceil((list.scrollTop + list.clientHeight) / ROW) + 5);
    inner.textContent = "";
    const top = Math.floor(list.scrollTop / ROW), bottom = Math.ceil((list.scrollTop + list.clientHeight) / ROW);
    inView = rows.slice(top, bottom).filter(r => r.entry).map(r => r.entry.id);
    if (chosen && !inView.includes(chosen) && rows.some(r => r.entry && r.entry.id === chosen)) inView.push(chosen);   // described
    for (let n = first; n < last; n++) {
      const r = rows[n], row = el("div", {className: "shader-row" + (r.head ? " head" : "") + (r.entry && picked.has(r.entry.id) ? " on" : "")
                                                     + (r.entry && r.entry.hidden ? " hidden" : "")});
      Object.assign(row.style, {top: n * ROW + "px", height: ROW + "px", paddingLeft: 4 + r.level * 12 + "px"});
      if (r.broken || r.brokenItem) brokenRow(r, row);
      else if (r.head && r.added) {
        row.textContent = r.head;
        row.title = "In a folder added in File > FFGL plugins: read where it is, so it isn't sorted here";
      } else if (r.head) {
        row.textContent = r.head;
        const here = folderAt && folderAt.kind === r.kind && folderAt.folder.join("/") === r.folder.join("/");
        row.classList.toggle("on", !!here);
        row.title = r.folder.length ? `${r.kind} / ${r.head}: click to rename or remove it, or to make a folder in it; drop ${r.kind} shaders here to move them in`
                                    : `Drop ${r.kind} shaders here to take them out of their folders`;
        row.onclick = () => { folderAt = {kind: r.kind, folder: r.folder}; draw(); folderButtons(); };
        row.ondragover = ev => {
          if (!dragging || dragging.kind !== r.kind || !ev.dataTransfer.types.includes(SHADER_ROWS)) return;
          ev.preventDefault();
          ev.dataTransfer.dropEffect = "move";
          row.classList.add("drop");
        };
        row.ondragleave = () => row.classList.remove("drop");
        row.ondrop = ev => {
          row.classList.remove("drop");
          if (!dragging || dragging.kind !== r.kind) return;
          ev.preventDefault();
          const ids = dragging.ids;
          dragging = null;
          moveShaders(r.kind, r.folder, ids);
        };
      } else {
        const e = r.entry;
        row.append(thumb(e.id));
        if (e.favourite) row.append(el("span", {className: "star", textContent: "★ ", title: "A favourite"}));
        row.append(e.name);
        if (e.credit) row.append(el("span", {className: "unit", textContent: " " + e.credit}));
        row.title = `${e.name} (${e.id} ${e.version})${e.hidden ? "\nHidden: not in the add menu" : ""}${e.file ? "\n" + e.file : ""}`;
        row.draggable = true;
        row.dataset.id = e.id;
        row.onclick = ev => (ev.detail === 2 ? place(e.id)                       // a double-click adds it
                             : choose(e.id, false, {add: ev.ctrlKey || ev.metaKey, range: ev.shiftKey}));
        row.ondragstart = ev => {
          ev.dataTransfer.setData(MODULE_DRAG, e.id);       // onto the graph: add it
          const m = picked.has(e.id) ? movable() : null;    // onto a folder's heading: move them (#478)
          dragging = m && m.kind === e.kind ? m : e.file && !e.added ? {kind: e.kind, ids: [e.id]} : null;
          if (dragging) ev.dataTransfer.setData(SHADER_ROWS, JSON.stringify(dragging));
          ev.dataTransfer.effectAllowed = dragging ? "copyMove" : "copy";
        };
        row.ondragend = () => { dragging = null; };
      }
      inner.append(row);
    }
    if (!rows.length && shown) inner.append(el("div", {className: "msg", textContent: brokenOnly.checked ? (find.value.trim() ? "None found" : "Nothing broken")
      : find.value.trim() ? "None found"
      : lastOnly.checked ? "Nothing from the last import is listed" : "Nothing in the Shaders folder yet: File > Scan and Import brings some in"}));
    askThumbs();
  }
  function thumb(id) {                      // its thumbnail, or a placeholder saying why there is none yet
    const t = thumbs[id];
    if (t && t.key) return el("img", {className: "shader-thumb", src: `/api/shader_thumb/${t.key}.png`, alt: "", draggable: false});
    const title = !t ? "" : t.error ? "No thumbnail: it doesn't compile or run" : t.none ? "No thumbnail: not a file on disk"
      : paused ? "Thumbnails wait while an Output is on air" : "Thumbnail coming";
    return el("span", {className: "shader-thumb" + (t && t.error ? " bad" : t && !t.none ? " wait" : ""), title});
  }
  const waiting = () => inView.some(id => !thumbs[id] || !Object.keys(thumbs[id]).length);
  // ask for the rows in view while any of them has no thumbnail yet (asks lapse: shader_thumbs.ASK_HOLD)
  async function askThumbs() {
    if (thumbing || !inView.length || !waiting() || Date.now() - thumbAt < 400) return;
    thumbing = true; thumbAt = Date.now();
    const ids = inView.slice();
    try {
      const r = await api("/api/shader_thumbs", {ids});
      if (!r.ok) return;
      const changed = ids.some(id => JSON.stringify(thumbs[id]) !== JSON.stringify(r.thumbs[id] || {none: true})) || r.paused !== paused;
      const failed = ids.some(id => r.thumbs[id] && r.thumbs[id].error && !(thumbs[id] && thumbs[id].error));   // Broken's count (#475)
      for (const id of ids) thumbs[id] = r.thumbs[id] || {none: true};
      paused = r.paused;
      if (changed) { draw(); describe(); }
      if (failed) look(true);
    } catch (err) { /* asked again at the next state */ }
    finally { thumbing = false; }
  }
  function choose(id, reveal, how = {}) {
    picked = shaderPick(rows.filter(r => r.entry).map(r => r.entry.id), picked, chosen, id, how);
    if (!how.range) chosen = id;            // the run's anchor stays where it was
    else if (chosen === null) chosen = id;
    folderAt = null;                        // a shader chosen: New folder makes one beside it (#478)
    if (reveal) {
      const n = rows.findIndex(r => r.entry && r.entry.id === id);
      if (n * ROW < list.scrollTop) list.scrollTop = n * ROW;
      else if ((n + 1) * ROW > list.scrollTop + list.clientHeight) list.scrollTop = (n + 1) * ROW - list.clientHeight;
      draw();
    }
    marked();
  }
  function marked() {                       // no redraw: a double-click's second click lands on the same row
    for (const row of inner.children) row.classList.toggle("on", row.dataset.id ? picked.has(row.dataset.id) : false);
    describe();
  }
  function describe() {
    const e = (shown || []).find(e => e.id === chosen && picked.has(e.id)), these = pickedEntries();
    add.disabled = !e;
    const n = these.length, many = n > 1 ? ` the ${n} picked` : " it";
    const hidden = n && these.every(x => x.hidden), fav = n && these.every(x => x.favourite);
    Object.assign(hide, {disabled: !n, textContent: hidden ? "Show" : "Hide",
                         title: hidden ? `Show${many} in the add menu again` : `Leave${many} out of the add menu and its search (patches still run ${n > 1 ? "them" : "it"})`});
    Object.assign(star, {disabled: !n, textContent: fav ? "Unfavourite" : "Favourite",
                         title: fav ? `Take${many} out of ★ Favourites` : `Put${many} in the add menu's ★ Favourites, first in its search`});
    Object.assign(trash, {disabled: !n, title: `Send${many} to the recycle bin, with ${n > 1 ? "their" : "its"} .vs, images and own folder (Restore there undoes it)`});
    folderButtons();
    details.textContent = "";
    if (brokenOnly.checked) return describeBroken();
    if (!e) return details.append(el("div", {className: "unit", textContent: "Choose one to see what it is"}));
    details.append(thumb(e.id), el("div", {className: "name", textContent: e.name}));
    const line = (label, text) => { if (text) { const d = el("div"); d.append(el("span", {className: "unit", textContent: label + " "}), text); details.append(d); } };
    line("Kind", e.kind + (e.folder.length ? " / " + e.folder.join(" / ") : ""));
    line("Module", `${e.id} ${e.version}`);
    line("Marked", [e.favourite && "★ Favourite", e.hidden && "Hidden: not in the add menu"].filter(Boolean).join(", "));
    line("Credit", e.credit);
    line("Categories", e.categories);
    line("On disk", e.file || "no: carried by a patch");
    if (thumbs[e.id] && thumbs[e.id].error) line("Doesn't compile", thumbs[e.id].error);
    if (e.added) line("From", "a folder added in File > FFGL plugins");
    if (used && used.id === e.id) {
      const d = el("div", {title: used.tip});
      d.append(used.text);
      details.append(d);
    } else {
      details.append(el("div", {className: "unit", textContent: "Used by: looking…"}));
      askUsed();
    }
    if (e.description) details.append(el("p", {className: "about", textContent: e.description}));
  }
  // Used by for the one described (#476): asked again only once the last ask has answered
  async function askUsed() {
    const id = chosen;
    if (id === null) return;
    if (usedAsking) { usedAgain = true; return; }   // asked again once this one answers
    usedAsking = true; usedAgain = false; usedAt = Date.now(); running = runningNow;
    let r;
    try { r = await (await fetch("/api/used_by?id=" + encodeURIComponent(id))).json(); }
    catch (err) { r = {ok: false, error: err.message}; }
    usedAsking = false;
    const list = (label, names) => names.length ? `${label}: ${names.join(", ")}` : "";
    const next = r.ok ? {id, text: r.text, tip: [list("Patches", r.patches), list("Groups", r.groups),
                                                 list("Presets", r.presets)].filter(Boolean).join("\n")}
                      : {id, text: "Used by: " + (r.error || "can't tell"), tip: ""};
    const changed = !used || used.id !== next.id || used.text !== next.text || used.tip !== next.tip;
    used = next;
    if (id !== chosen || usedAgain) askUsed();      // chosen another, or the running patch changed, meanwhile
    else if (changed) describe();
  }
  function update(s) {
    if (!box) build();
    if (box.offsetParent === null) { usedAt = 0; return; }  // not on screen: nothing to ask (Used by again as it opens)
    runningNow = (s.instances || []).map(i => i.module_id).sort().join(" ");
    const described = chosen !== null && picked.has(chosen) && (shown || []).some(e => e.id === chosen);
    if (described && (runningNow !== running || Date.now() - usedAt > USED_AGAIN)) askUsed();
    const mods = (s.graph || {}).modules;
    if (mods && mods !== seen) {            // what is offered changed (a rescan, an import): ask again
      seen = mods;
      sig = mods.filter(m => m.kind).map(m => `${m.id} ${m.version} ${m.folder.join("/")}`).join("|");
      thumbs = {};                          // a rescan may have changed a file: ask again
    }
    if (!busy && (shown === null || wanted() !== asked)) look();
    else askThumbs();                       // keeps asking while thumbnails in view are on their way
  }
  // the Scan and Import dialog's Review in Shader manager (#479): the Last import filter on, with no search,
  // looked at as the pane is shown (update) or now if it is
  function review() {
    if (!box) build();
    lastOnly.checked = true;
    find.value = "";
    look(true);
  }
  return {update, review};
})();
// An Auto (a Trigger with a fade, such as the Mixer's): the button says what it moves.
function autoButton(b, fade) {
  b.textContent = "Auto";
  b.title = "Fades " + fade.parameter.replace(/_/g, " ") + " to the other end over the beats its "
    + fade.beats.replace(/_/g, " ") + " says; moving it by hand stops the fade";
}
