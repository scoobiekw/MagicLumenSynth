// ---------------------------------------------------------------- tiles (#76)
// Every pane tiled by the patch's layout (layout.py, in /api/state): splits of panes with shared
// gutters. This page shows one window's panes (?window=<id>; the host's own is "main"); the rest
// wait in #parked, where a Viewer counts as not shown (so it isn't sent frames): hidden panes and
// the tabs a group isn't showing. Drag a pane's bar (or a tab) onto another pane's edge to split
// there, or onto its middle or bar to make them a tab group; click a tab to show it; "–" hides a
// pane (Window shows it again); drag a gutter to resize. Drag a pane (or a tab) out of every window
// to give it a window of its own there, or onto a pane in another window to move it there (the menu
// bar's View > Panes and Window > New window do the same without dragging). The host keeps the layout
// (POST /api/layout), so every window follows it; the main window opens and closes the pane windows
// (window.py) to match.
const tiles = (() => {
  const L = () => CFG.layout;               // pane ids, names, a Viewer pane's prefix, the default layout (layout.py)
  const DOM = {parameters: "instances"};    // a pane whose element id isn't the pane's own
  const el = (tag, cls) => Object.assign(document.createElement(tag), cls ? {className: cls} : {});
  let sig = "", shownWith = {}, waiting = [], dragging = false, synced = "", sentBounds = "", windowIds = [];
  const change = op => api("/api/layout", op);
  function element(id) {
    if (id.startsWith(L().viewer_prefix)) return viewerPanes.box(id.slice(L().viewer_prefix.length));
    return L().fixed.includes(id) || L().optional.includes(id) ? $(DOM[id] || id) : null;
  }
  function name(id, s) {
    if (!id.startsWith(L().viewer_prefix)) return L().names[id] || id;
    const vid = id.slice(L().viewer_prefix.length), v = (s.viewers || []).find(v => v.id === vid);
    return v ? v.name : vid;
  }
  function side(e, rect) {                  // where a dropped pane goes: the nearest edge, or the middle
    const x = (e.clientX - rect.left) / rect.width, y = (e.clientY - rect.top) / rect.height;
    const edges = [["left", x], ["right", 1 - x], ["top", y], ["bottom", 1 - y]].sort((a, b) => a[1] - b[1]);
    return edges[0][1] < 0.3 ? edges[0][0] : "center";
  }
  let dragged = null;                       // the pane being dragged (dragover can't read the data)
  let alone = false;                        // this is a pane window with one pane: it has its own already
  // a pane or tab whose drag ended with no drop taking it: let go outside every window, it gets one there
  async function tornOff(e, pane, box) {
    if (e.dataTransfer.dropEffect !== "none" || alone) return;
    const {width, height} = box.getBoundingClientRect(), x = e.screenX, y = e.screenY;
    let bounds = null;
    if (window.pywebview) {                 // the app: only the host sees every window (and Esc)
      const app = window.pywebview.api;
      if (app && app.drop_bounds) try { bounds = await app.drop_bounds(width, height); } catch (err) { return; }
    } else if (x < screenX || y < screenY || x >= screenX + outerWidth || y >= screenY + outerHeight)
      bounds = [x - 40, y - 12, Math.max(width, 480), Math.max(height, 320)].map(Math.round);
    if (bounds) change({op: "window", pane, window: null, bounds});
  }
  function tile(leaf, s) {                  // a pane, or a tab group showing its active pane
    const members = leaf.tabs || [leaf.pane], id = leaf.tabs ? leaf.active : leaf.pane;
    const box = el("div", "tile"), bar = el("div", "tile-bar"), body = el("div", "tile-body");
    box.dataset.pane = id;
    bar.draggable = true;
    bar.title = "Drag onto another pane: its middle makes tabs, an edge splits. Drag out of the window: a window of its own";
    const start = (e, pane) => {
      e.stopPropagation();
      dragged = pane;
      e.dataTransfer.setData("text/x-pane", pane); e.dataTransfer.effectAllowed = "move";
    };
    if (leaf.tabs) {
      const tabs = el("span", "tabs");
      for (const p of members) {
        const t = Object.assign(el("button", "tab" + (p === id ? " active" : "")), {textContent: name(p, s), draggable: true,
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
    const mark = el("div", "drop"); mark.hidden = true;
    const where = e => e.target.closest(".tile-bar") ? "center" : side(e, box.getBoundingClientRect());
    const own = () => members.includes(dragged);
    box.ondragover = e => {
      if (!e.dataTransfer.types.includes("text/x-pane")) return;
      const at = where(e);
      if (own() && (members.length === 1 || at === "center")) { mark.hidden = true; return; }    // nowhere new
      e.preventDefault();
      const half = {left: [0, 0, 50, 100], right: [50, 0, 50, 100], top: [0, 0, 100, 50],
                    bottom: [0, 50, 100, 50], center: [0, 0, 100, 100]}[at];
      Object.assign(mark.style, {left: half[0] + "%", top: half[1] + "%", width: half[2] + "%", height: half[3] + "%"});
      mark.className = "drop " + (at === "center" ? "as-tab" : "as-split");
      mark.replaceChildren(Object.assign(el("span"), {textContent: at === "center" ? "Add as a tab" : "Split " + at}));
      mark.hidden = false;
    };
    box.ondragleave = e => { if (!box.contains(e.relatedTarget)) mark.hidden = true; };
    box.ondrop = e => {
      e.preventDefault();
      mark.hidden = true;
      const pane = e.dataTransfer.getData("text/x-pane"), at = where(e);
      dragged = null;
      if (!pane) return;
      if (at === "center") { if (!members.includes(pane)) change({op: "tab", pane, to: id}); return; }
      const target = members.find(p => p !== pane);      // dragged out of its own group: beside the rest
      if (target) change({op: "move", pane, to: target, side: at});
    };
    const content = element(id);
    if (content) { body.append(content); shownWith[id] = content; }
    else waiting.push(id);                  // its box is built later (lazily, in its first update): place it then
    box.append(bar, body, mark);
    return box;
  }
  function reveal(instance) {               // scroll the Parameters pane (if this window shows it) to an instance
    const params = shownWith.parameters, body = params && params.closest(".tile-body");
    const box = body && params.querySelector(`.instance[data-id="${CSS.escape(instance)}"]`);
    if (!box) return false;
    cards.show(instance);
    const top = () => Math.max(0, unzoom(box.getBoundingClientRect().top - body.getBoundingClientRect().top) + body.scrollTop - 6);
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
    if (mine && mine.root) root.append(node(mine.root, [], s));
    else root.append(Object.assign(el("div", "empty"), {textContent: mine ? "Every pane is hidden or in another window: Window shows them, or drag one back here"
                                                                     : "This window's panes have gone back to the main window"}));
    const bare = mine && !mine.root;         // no pane to drop one on: the whole window takes it
    root.ondragover = bare ? e => { if (e.dataTransfer.types.includes("text/x-pane")) e.preventDefault(); } : null;
    root.ondrop = bare ? e => {
      e.preventDefault();
      const pane = e.dataTransfer.getData("text/x-pane");
      if (pane) change({op: "window", pane, window: WINDOW});
    } : null;
  }
  // what the self-test reads: this window, the panes it shows, and the layout's other windows
  window.paneReport = () => ({window: WINDOW, panes: Object.keys(shownWith),
                              layout_windows: windowIds.filter(w => w !== "main")});
  return {update, reveal};
})();
