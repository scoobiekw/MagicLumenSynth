// ---------------------------------------------------------------- tiles (#76)
// Every pane tiled by the patch's layout (layout.py, in /api/state): splits of panes with shared
// gutters. This page shows one window's panes (?window=<id>; the host's own is "main"); the rest
// wait in #parked, where a Viewer counts as not shown (so it isn't sent frames): hidden panes and
// the tabs a group isn't showing. Drag a pane's bar (or a tab) onto another pane's edge to split
// there, or onto its middle or bar to make them a tab group; click a tab to show it; "–" hides a
// pane (Window shows it again); drag a gutter to resize. Drag a pane (or a tab) out of every window
// to give it a window of its own there, or onto a pane in another window to move it there (the menu
// bar's View > Panes and Window > New window do the same without dragging). A pane window dragged by
// its title bar onto another window docks there the same way. The host keeps the layout
// (POST /api/layout), so every window follows it; the main window opens and closes the pane windows
// (window.py) to match.
const tiles = (() => {
  const L = () => CFG.layout;               // pane ids, names, a Viewer pane's prefix, the default layout (layout.py)
  const DOM = {parameters: "instances"};    // a pane whose element id isn't the pane's own
  const el = (tag, cls) => Object.assign(document.createElement(tag), cls ? {className: cls} : {});
  let sig = "", shownWith = {}, waiting = [], dragging = false, synced = "", sentBounds = "", windowIds = [];
  const change = op => api("/api/layout", op);
  let lent = null;                          // {pane, home}: a pane out of its tile, filling the window (lend)
  function element(id) {
    if (lent && id === lent.pane) return null;            // not the tiles' to place just now
    if (id.startsWith(L().viewer_prefix)) return viewerPanes.box(id.slice(L().viewer_prefix.length));
    return L().fixed.includes(id) || L().optional.includes(id) ? $(DOM[id] || id) : null;
  }
  function name(id, s) {
    if (!id.startsWith(L().viewer_prefix)) return L().names[id] || id;
    const vid = id.slice(L().viewer_prefix.length), v = (s.viewers || []).find(v => v.id === vid);
    return v ? v.name : vid;
  }
  function side(cx, cy, rect) {             // where a dropped pane goes: the nearest edge, or the middle
    const x = (cx - rect.left) / rect.width, y = (cy - rect.top) / rect.height;
    const edges = [["left", x], ["right", 1 - x], ["top", y], ["bottom", 1 - y]].sort((a, b) => a[1] - b[1]);
    return edges[0][1] < 0.3 ? edges[0][0] : "center";
  }
  // Where a drag would go. `what` is {pane}, or {window}: a pane window dragged by its title bar, which
  // the host follows (pane_drag.py), as it does any drag over a window but the one it began in.
  const places = new Map();                 // each tile here -> {id: the pane it shows, members}
  const mark = el("div", "drop"); mark.append(el("span"));
  function place(what, x, y) {              // {box, id, at}, or null: nowhere, or where it already is
    const hit = document.elementFromPoint(x, y), root = $("tiles");
    if (what.window === WINDOW || !hit || !root.contains(hit)) return null;
    if (!places.size) return shownWindow ? {box: root, id: null, at: "center"} : null;      // no pane left: all of it
    const box = hit.closest(".tile"), here = places.get(box);
    if (!here) return null;
    const at = hit.closest(".tile-bar") ? "center" : side(x, y, box.getBoundingClientRect());
    if (here.members.includes(what.pane) && (here.members.length === 1 || at === "center")) return null;
    return {box, id: here.id, at, members: here.members};
  }
  function over(what, x, y) {               // show where it would go; whether it would go anywhere
    const p = what && place(what, x, y);
    if (!p) { mark.remove(); return false; }
    const half = {left: [0, 0, 50, 100], right: [50, 0, 50, 100], top: [0, 0, 100, 50],
                  bottom: [0, 50, 100, 50], center: [0, 0, 100, 100]}[p.at];
    Object.assign(mark.style, {left: half[0] + "%", top: half[1] + "%", width: half[2] + "%", height: half[3] + "%"});
    mark.className = "drop " + (p.at === "center" ? "as-tab" : "as-split");
    mark.firstChild.textContent = (!p.id ? "Put it here" : p.at === "center" ? "Add as a tab" : "Split " + p.at)
                                  + (what.window ? " (hold Ctrl to keep it a window)" : "");
    if (mark.parentNode !== p.box) p.box.append(mark);
    return true;
  }
  function drop(what, x, y) {               // put it there; whether it went
    const p = place(what, x, y);
    mark.remove();
    if (!p) return false;
    if (what.window) change({op: "dock", window: what.window, to: p.id, side: p.at});
    else if (!p.id) change({op: "window", pane: what.pane, window: WINDOW});
    else if (p.at === "center") change({op: "tab", pane: what.pane, to: p.id});
    else change({op: "move", pane: what.pane, to: p.members.find(m => m !== what.pane), side: p.at});     // out of its own group: beside the rest
    return true;
  }
  let shownWindow = false;                  // this window is in the layout
  let alone = false;                        // this is a pane window with one pane: it has its own already

  // In the app on Windows the page follows the mouse itself (WindowApi.pane_drags): a browser's own
  // drag has the system's "not allowed" cursor outside the window, whatever letting go there does.
  let follows = false, asked = false;
  const app = () => window.pywebview && window.pywebview.api;
  async function askFollows() {
    if (asked || !app() || !app().pane_drags) return;
    asked = true;
    follows = !!await app().pane_drags();
    for (const e of document.querySelectorAll("#tiles [draggable]")) e.draggable = !follows;
  }
  function pull(e, pane, box) {             // a press on a pane's bar or a tab: a drag once it has moved
    const root = $("tiles"), what = {pane}, rect = box.getBoundingClientRect();
    const [width, height] = alone ? [0, 0] : [rect.width, rect.height];      // of the window it would get: none for the only pane of one
    let on = false, asking = false, covered = false;       // covered: another window is under the mouse
    const here = m => m.clientX >= 0 && m.clientY >= 0 && m.clientX < innerWidth && m.clientY < innerHeight;
    const ask = async () => {
      if (asking) return;
      asking = true;
      const r = await app().pane_over(WINDOW, pane, width, height, name(pane, STATE));
      asking = false;
      covered = !!r && r.window !== WINDOW;
      if (on && covered) over(null);
      if (!on) app().pane_over(WINDOW, null);              // it ended while the host looked
    };
    const move = m => {
      if (!on) {
        if (Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < 6) return;
        on = dragging = true;
        root.setPointerCapture(e.pointerId);               // the moves outside the window too, and its cursor
        document.documentElement.classList.add("pulling");
      }
      over(here(m) && !covered ? what : null, m.clientX, m.clientY);
      ask();
    };
    const end = () => {
      removeEventListener("pointermove", move); removeEventListener("pointerup", up);
      removeEventListener("pointercancel", cancel); removeEventListener("keydown", key, true);
      removeEventListener("lostpointercapture", cancel);
      on = dragging = false;
      document.documentElement.classList.remove("pulling");
      over(null);
    };
    const cancel = () => { const was = on; end(); if (was) app().pane_over(WINDOW, null); };
    const key = k => { if (on && k.key === "Escape") { k.preventDefault(); k.stopImmediatePropagation(); cancel(); } };
    const up = async m => {
      const was = on;
      end();
      if (!was) return;
      const r = await app().pane_let_go(WINDOW, pane, width, height);
      if (r && r.bounds) change({op: "window", pane, window: null, bounds: r.bounds});
      else if ((!r || r.window === WINDOW) && here(m)) drop(what, m.clientX, m.clientY);
    };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
    addEventListener("pointercancel", cancel); addEventListener("keydown", key, true);
    addEventListener("lostpointercapture", cancel);        // the system took the mouse (it follows a pointerup too)
  }

  // Elsewhere, a browser's own drag and drop. A drag over another window's tiles says only its type.
  let dragged = null;                       // the pane being dragged (dragover can't read the data)
  // a pane or tab whose drag ended with no drop taking it: let go outside every window, it gets one there
  async function tornOff(e, pane, box) {
    if (e.dataTransfer.dropEffect !== "none" || alone) return;
    const {width, height} = box.getBoundingClientRect(), x = e.screenX, y = e.screenY;
    let bounds = null;
    if (window.pywebview) {                 // the app: only the host sees every window (and Esc)
      if (app() && app().drop_bounds) try { bounds = await app().drop_bounds(width, height); } catch (err) { return; }
    } else if (x < screenX || y < screenY || x >= screenX + outerWidth || y >= screenY + outerHeight)
      bounds = [x - 40, y - 12, Math.max(width, 480), Math.max(height, 320)].map(Math.round);
    if (bounds) change({op: "window", pane, window: null, bounds});
  }
  function takeDrops(root) {
    const ours = e => e.dataTransfer.types.includes("text/x-pane");
    root.ondragover = e => { if (ours(e) && over({pane: dragged}, e.clientX, e.clientY)) e.preventDefault(); };
    root.ondragleave = e => { if (!root.contains(e.relatedTarget)) over(null); };
    root.ondrop = e => {
      if (!ours(e)) return;
      e.preventDefault();
      const pane = e.dataTransfer.getData("text/x-pane");
      dragged = null;
      if (pane) drop({pane}, e.clientX, e.clientY);
    };
  }
  function tile(leaf, s) {                  // a pane, or a tab group showing its active pane
    const members = leaf.tabs || [leaf.pane], id = leaf.tabs ? leaf.active : leaf.pane;
    const box = el("div", "tile"), bar = el("div", "tile-bar"), body = el("div", "tile-body");
    box.dataset.pane = id;
    places.set(box, {id, members});
    bar.draggable = !follows;
    bar.onpointerdown = e => {
      // not a finger: the host goes by the mouse, which is somewhere else
      if (!follows || e.button || e.pointerType === "touch" || e.target.closest("button:not(.tab), select, input, a")) return;
      const tab = e.target.closest(".tab");
      pull(e, tab ? tab.dataset.pane : id, box);
    };
    bar.title = "Drag onto another pane: its middle makes tabs, an edge splits. Drag out of the window: a window of its own";
    const start = (e, pane) => {
      e.stopPropagation();
      dragged = pane;
      e.dataTransfer.setData("text/x-pane", pane); e.dataTransfer.effectAllowed = "move";
    };
    if (leaf.tabs) {
      const tabs = el("span", "tabs");
      for (const p of members) {
        const t = Object.assign(el("button", "tab" + (p === id ? " active" : "")), {textContent: name(p, s), draggable: !follows,
          title: "Click to show; drag onto an edge to split, onto another pane to join it, or out of the window for a window of its own"});
        t.dataset.pane = p;
        t.onclick = () => { if (p !== id) change({op: "activate", pane: p}); };
        t.ondragstart = e => start(e, p);
        tabs.append(t);
      }
      bar.append(tabs);
    } else bar.append(Object.assign(el("span", "name"), {textContent: name(id, s)}));
    const caption = id.startsWith(L().viewer_prefix) && viewerPanes.caption(id.slice(L().viewer_prefix.length));
    if (caption) bar.append(caption);       // what a Viewer shows, in its bar, off the picture (#406)
    const hide = Object.assign(el("button", "small hide"), {textContent: "–", title: "Hide this pane (Window shows it again)"});
    hide.onclick = () => change({op: "hide", pane: id});
    hide.onmousedown = e => e.stopPropagation();
    bar.append(hide);
    bar.ondragstart = e => start(e, id);
    bar.ondragend = e => {                  // a tab's too: it bubbles here
      const pane = dragged;
      dragged = null;
      if (pane) tornOff(e, pane, box);
    };
    const content = element(id);
    if (content) { body.append(content); shownWith[id] = content; }
    else waiting.push(id);                  // its box is built later (lazily, in its first update): place it then
    box.append(bar, body);
    return box;
  }
  function reveal(instance) {               // scroll the Parameters pane (if this window shows it) to an instance
    const params = shownWith.parameters, body = params && params.closest(".tile-body");
    const box = body && params.querySelector(`.instance[data-id="${CSS.escape(instance)}"]`);
    if (!box) return false;
    cards.show(instance);
    const bar = params.querySelector(".params-bar"), over = bar ? bar.offsetHeight : 0;      // it stays on top as the cards scroll
    const top = () => Math.max(0, unzoom(box.getBoundingClientRect().top - body.getBoundingClientRect().top) + body.scrollTop - 6 - over);
    if (Math.abs(top() - body.scrollTop) < 1) return true;
    body.scrollTo({top: top(), behavior: "smooth"});
    // the cards passed on the way build their bodies and may grow (cards, #580): once there, land on it
    const land = () => { if (Math.abs(top() - body.scrollTop) > 2) body.scrollTo({top: top()}); };
    if ("onscrollend" in body) {
      body.addEventListener("scrollend", land, {once: true});
      setTimeout(() => body.removeEventListener("scrollend", land), 2000);
    } else setTimeout(land, 1000);             // Safari has no scrollend: a smooth scroll is over by then
    return true;
  }
  function gutter(split, path, i, node) {
    const g = el("div", "gutter");
    g.onmousedown = e => {
      e.preventDefault();
      const row = node.split === "row", slots = [...split.children].filter(c => c.classList.contains("slot"));
      const a = slots[i], b = slots[i + 1], sizes = node.sizes.slice();
      const span = unzoom(row ? split.getBoundingClientRect().width : split.getBoundingClientRect().height) - (slots.length - 1) * 6;
      const start = row ? e.clientX : e.clientY, pair = sizes[i] + sizes[i + 1];
      dragging = true; g.classList.add("dragging");
      const move = m => {
        const d = unzoom((row ? m.clientX : m.clientY) - start) / span;
        sizes[i] = Math.min(Math.max(node.sizes[i] + d, 0.03), pair - 0.03);
        sizes[i + 1] = pair - sizes[i];
        a.style.flexGrow = sizes[i]; b.style.flexGrow = sizes[i + 1];
      };
      const up = () => {
        removeEventListener("mousemove", move); removeEventListener("mouseup", up);
        dragging = false; g.classList.remove("dragging");
        change({op: "resize", window: WINDOW, path, sizes});
      };
      addEventListener("mousemove", move); addEventListener("mouseup", up);
    };
    return g;
  }
  function node(n, path, s) {
    if (n.pane !== undefined || n.tabs) return tile(n, s);
    const split = el("div", "split " + n.split);
    n.children.forEach((c, i) => {
      if (i) split.append(gutter(split, path, i - 1, n));
      const slot = el("div", "slot");
      slot.style.flex = `${n.sizes[i]} 1 0px`;
      slot.append(node(c, path.concat(i), s));
      split.append(slot);
    });
    return split;
  }
  function syncWindows(layout) {            // the main window opens the pane windows the layout has
    if (WINDOW !== "main") return;
    const others = layout.windows.filter(w => w.id !== "main");
    const want = JSON.stringify(others.map(w => w.id));
    if (want === synced) return;
    if (window.pywebview && window.pywebview.api && window.pywebview.api.sync_windows) {
      window.pywebview.api.sync_windows(others);
      synced = want;
    } else if (!window.pywebview) {         // in a browser: a tab or window per pane window
      for (const w of others) {
        if (JSON.parse(synced || "[]").includes(w.id)) continue;
        const [left, top, width, height] = w.bounds || [];      // a pane dragged out: where it was let go
        window.open(`/?window=${w.id}`, w.id, w.bounds ? `popup,left=${left},top=${top},width=${width},height=${height}` : "");
      }
      synced = want;
    }
  }
  async function reportBounds(layout) {     // a pane window says where it is, so it reopens there
    if (WINDOW === "main") return;
    const b = [screenX, screenY, outerWidth, outerHeight].map(Math.round), now = JSON.stringify(b);
    if (now === sentBounds) return;
    // in the app, its frame (window.py): what the page sees of itself is its inside. pywebview
    // adds its API after the page starts: until then, report nothing (the next poll tries again)
    const inApp = new URLSearchParams(location.search).has("app");     // window.py opened it
    const app = window.pywebview && window.pywebview.api;
    if (inApp && !(app && app.window_bounds)) return;
    sentBounds = now;
    let frame = b;
    if (inApp) {
      try { frame = await app.window_bounds(WINDOW); } catch (e) { sentBounds = ""; return; }
    }
    const saved = (layout.windows.find(w => w.id === WINDOW) || {}).bounds;
    if (frame && JSON.stringify(frame) !== JSON.stringify(saved || null)) change({op: "bounds", window: WINDOW, bounds: frame});
  }
  function update(s) {
    const layout = s.layout || L().default;
    windowIds = layout.windows.map(w => w.id);
    const mine = layout.windows.find(w => w.id === WINDOW);
    shownWindow = !!mine;
    askFollows();
    alone = WINDOW !== "main" && !!mine && !!mine.root && (mine.root.pane !== undefined || (mine.root.tabs || []).length === 1);
    syncWindows(layout);
    if (s.layout) reportBounds(layout);
    const names = JSON.stringify((s.viewers || []).map(v => [v.id, v.name]));
    const now = JSON.stringify([mine ? mine.root : null, windowIds, names]);
    const stale = Object.entries(shownWith).some(([id, e]) => element(id) !== e) || waiting.some(element);
    window.layoutShown = true;
    if (dragging || (now === sig && !stale)) return;
    if (sig) menubar.refresh();              // Window's checks follow at once
    sig = now;
    const parked = $("parked"), root = $("tiles");
    for (const [id, e] of Object.entries(shownWith)) if (element(id) === e) parked.append(e);   // not a removed Viewer's
    shownWith = {};
    waiting = [];
    root.textContent = "";
    places.clear();
    if (!root.ondrop) takeDrops(root);
    if (mine && mine.root) root.append(node(mine.root, [], s));
    else root.append(Object.assign(el("div", "empty"), {textContent: mine ? "Every pane is hidden or in another window: Window shows them, or drag one back here"
                                                                     : "This window's panes have gone back to the main window"}));
  }
  // A pane's element moved into `into`, to fill the window (the Outputs window's, #964), and back. The
  // tiles stay as they are behind it, so the other panes keep their places and scroll positions.
  function lend(pane, into) {
    const e = element(pane);
    if (!e) return false;
    lent = {pane, home: e.parentNode === $("parked") ? null : e.parentNode};
    delete shownWith[pane];
    into.append(e);
    return true;
  }
  function giveBack() {
    if (!lent) return;
    const {pane, home} = lent;
    lent = null;
    const e = element(pane);
    if (home && home.isConnected) { home.append(e); shownWith[pane] = e; }
    else $("parked").append(e);       // not in sight, or the tiles were rebuilt: theirs waits for it (update)
    if (STATE) update(STATE);
  }
  // what the self-test reads: this window, the panes it shows, and the layout's other windows
  window.paneReport = () => ({window: WINDOW, panes: Object.keys(shownWith),
                              layout_windows: windowIds.filter(w => w !== "main")});
  window.paneDrag = {over, drop};           // what the host tells of a drag it follows
  return {update, reveal, lend, giveBack};
})();
