// ---------------------------------------------------------------- node graph (#77)
// Instances as boxes and wires between their ports (node_graph.py: /api/state's "graph"). Each kind
// has its colour on ports and wires, a field-driven parameter has its own small port, and the wire
// that closes a feedback loop is dashed. Drag a module from the bar onto a wire to insert it (main
// input to main output) or anywhere else to add it unwired (click it: added unwired, placed for
// you). Drag from an output onto an input to wire them (onto a Router's wired input or its box, a
// wire or a dropped library Group takes its lowest free input, keeping the others; Shift+drop
// replaces the wired one; #717); a wire dropped on a Group's box or its wired input gives the Group
// that source (below); drag a wired input off into space to unwire it; select a box or
// a wire and press Delete (or Remove) to remove it; drag a box by its head to move it, anywhere (above or left of the others too). Drag the background to draw a box:
// the boxes it touches are selected (Shift+drag adds them, Ctrl+drag takes them out; #260), a click
// there selects none; Shift-click a box to add it or take it out (Ctrl+A: every box). Which drag
// selects and which pans, what the wheel does and which modifier adds are Mouse navigation's
// (File > Settings > Keys, #455: mouseNav); the LumenSynth Profile's are described here. Selected boxes
// move together, as one edit, and Delete removes them as one edit. Ctrl+C copies them to the clipboard as text (POST /api/graph/copy: JSON, see
// looks.cut); Ctrl+V pastes such text at the pointer, from this patch or another, Ctrl+Shift+V with
// the wires into them from outside too (POST /api/graph/paste), Ctrl+D duplicates them beside
// themselves (POST /api/graph/duplicate): each is one live edit, and the copies are selected.
// Every change is a live edit (POST /api/edit). Clicking a box makes its instance
// the last Preview and brings its parameters into view (POST /api/select). Double-click a box's
// title (or Edit > Rename selected) to name it: Enter keeps the name, Esc doesn't; its id stays its
// address. Middle-drag or Alt+drag pans (or Middle-drag and Right-drag; Background drag > Pan: a
// plain drag on the background too, as before #260), the wheel zooms about the pointer (or pans,
// Ctrl+wheel or a pinch zooming), Fit (F) shows every box;
// that view is this window's own. Boxes are drawn where node_graph.places puts them (a box without
// a position: the layout's place, below the placed ones). Tidy (View > Tidy node graph) lays out
// every box (POST /api/graph/tidy) and fits the view. Ctrl+Z / Ctrl+Y (or Ctrl+Shift+Z), while the
// pane has the focus, and Edit > Undo / Redo undo and redo node graph edits, a Tidy too: the host
// keeps the history (graph_history.py). Boxes show static thumbnails (thumbs.py), dimmed while idle.
// Ctrl+G (Edit > Group) collapses the selected boxes into a Group (groups.py): one box with a
// Group port per wire crossing the selection's edge, a thumbnail of its first output and a badge;
// Ctrl+Shift+G ungroups. Double-click a Group's box (or select it and press Tab) to open it: only
// its members show, with an In box (a point per source outside, by its name, to drag wires from) and
// an Out box standing for its Group ports, and a breadcrumb (Patch ›
// Group 1); Esc, the breadcrumb or any right-click menu's "Back to the patch" goes back. A Group's box moves, renames, copies, duplicates and
// deletes (its members) as a box does; wires drawn to its ports are the patch's own wires into and
// out of the members inside. Each is one live edit, one undo step.
// A Group's inputs (groups.py): a wire dropped on a closed Group's box, or on an input of it that is
// wired (Shift: replace it), holds its source on the Group. Until it is wired to a member it has an
// input row and a wire of its own on the box, and a point in In, to wire it from inside; dragging
// that wire off, or Delete, lets it go. Unwiring an In point's last wire inside keeps the point.
// window.graphReport() and window.graphExercise() are for the self-test (window.py).
// What a mousedown in the node graph starts (#260, #455): "pan", a selection box that "select"s,
// "add"s or "remove"s, or null (the box, port or wire under it has it), as Mouse navigation (nav:
// mouseNav) says. The pan drags (middle, and Alt or right) pan anywhere in the graph; the others
// start only on its background, a plain drag as Background drag says.
function graphDrag(e, onBackground, nav) {
  const rightPans = nav && nav.pan === "middle_right";
  if (e.button === 1 || (rightPans ? e.button === 2 : e.button === 0 && e.altKey)) return "pan";
  if (e.button !== 0 || !onBackground) return null;
  return selectMode(e, nav) || (nav && nav.background_drag === "pan" ? "pan" : "select");
}
// What the wheel does over the node graph (#455): "zoom", or "pan" as Mouse navigation's Wheel
// says, a pinch (a wheel with ctrlKey, as browsers send it) or Ctrl/Cmd+wheel zooming then
function wheelDoes(e, nav) {
  return nav && nav.wheel === "pan" && !e.ctrlKey && !e.metaKey ? "pan" : "zoom";
}
// How far a panning wheel moves the view, [dx, dy] in screen pixels: a line's deltaMode counts 16
// pixels a line; Shift with a plain wheel pans sideways
function wheelPan(e) {
  const k = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
  let dx = e.deltaX * k, dy = e.deltaY * k;
  if (e.shiftKey && !dx) [dx, dy] = [dy, 0];
  return [-dx, -dy];
}
// the node graph's hint (#260, #455): how to add, select and pan, as Mouse navigation says;
// [the line, its tooltip]
function graphHint(nav) {
  nav = nav || {};
  const mod = typeof navigator !== "undefined" && /Mac/.test(navigator.platform || "") ? "Cmd" : "Ctrl";
  const [adds, removes] = nav.selection === "mod_adds" ? [mod, "Shift"] : ["Shift", mod];
  const panDrag = nav.pan === "middle_right" ? "right-drag" : "Alt+drag";
  const pans = `middle-drag or ${panDrag} pans` + (nav.pan === "middle_right" ? " (a right click still adds)" : "");
  const wheel = nav.wheel === "pan" ? `the wheel pans, ${mod}+wheel or a pinch zooms` : "the wheel zooms";
  const text = nav.background_drag === "pan"
    ? `Right-click or Tab to add a module; drag to pan, ${adds}+drag adds to the selection`
    : `Right-click or Tab to add a module; drag to select, ${panDrag[0].toUpperCase() + panDrag.slice(1)} to pan`;
  const tip = (nav.background_drag === "pan"
    ? `Drag the background to pan; ${adds}+drag selects the boxes it touches, ${removes}+drag takes them out; `
    : `Drag the background to select the boxes it touches (a click there selects none); ${adds}+drag adds them, `
      + `${removes}+drag takes them out; drag a selected box to move them all; `)
    + `${adds}+click adds a box or takes it out, ${removes}+click takes it out; ${pans}; ${wheel} `
    + "(File > Settings > Keys > Mouse navigation)";
  return [text, tip];
}
// the selection a click on box `id` with a selectMode of `mode` ("add" or "remove") leaves: add
// toggles it in or out, remove takes it out
function clickPick(mode, was, id) {
  const now = new Set(was);
  if (mode === "remove" || now.has(id)) now.delete(id); else now.add(id);
  return [...now];
}
// the boxes a selection box of `mode` leaves selected: those it touches (hit), or was with them
// added or taken out
function marqueePick(mode, was, hit) {
  if (mode === "add") return [...new Set([...was, ...hit])];
  if (mode === "remove") return [...was].filter(id => !hit.includes(id));
  return [...hit];
}
// Which input of `box` (the graph's instance) a drop onto its input `port` (null: onto the box
// itself) wires, given the patch's `wires` (scoobiekw/MagicLumenSynth#717): onto a Router, a drop
// adds an input, so a wired input, or the box, gives the Router's lowest free input (a gap
// first, else its spare) and what is wired stays; `replace` (Shift held) wires the input dropped
// on, as on any other module. Null: nothing to wire.
function routerTarget(box, wires, port, replace) {
  const wired = new Set(wires.filter(w => w.to[0] === box.id).map(w => w.to[1]));
  if (!box.router || (port && (replace || !wired.has(port)))) return port;
  const free = box.inputs.map(p => p.id).filter(id => /^input\d+$/.test(id) && !wired.has(id))
    .sort((a, b) => Number(a.slice(5)) - Number(b.slice(5)));
  return free.length ? free[0] : port;
}
// The node graph's find box (#670): the boxes whose name, or module's id or name, has `query` in it
// (any case), and the Groups whose name has, each with the Group it is in (group: its id, or null at
// the top level; group_name). Names that start with it come first, then names that have it, then
// modules'; by name within each; at most `most`.
function findBoxes(graph, query, most = 30) {
  const q = (query || "").trim().toLowerCase();
  if (!q || !graph) return [];
  const groups = graph.groups || [], inside = {};
  for (const g of groups) for (const m of g.members) inside[m] = g;
  const moduleNames = Object.fromEntries((graph.modules || []).map(m => [m.id, m.name]));
  const has = s => String(s || "").toLowerCase().includes(q);
  const rank = (name, modules) => {
    const n = String(name || "").toLowerCase();
    return n.startsWith(q) ? 0 : n.includes(q) ? 1 : modules.some(has) ? 2 : -1;
  };
  const found = [];
  for (const g of groups) {
    const r = rank(g.name, []);
    if (r >= 0) found.push({id: g.id, name: g.name, module: "Group", group: null, group_name: "", rank: r});
  }
  for (const b of graph.instances || []) {
    const g = inside[b.id], r = rank(b.name, [b.module, moduleNames[b.module]]);
    if (r >= 0) found.push({id: b.id, name: b.name || b.id, module: moduleNames[b.module] || b.module,
                            group: g ? g.id : null, group_name: g ? g.name : "", rank: r});
  }
  found.sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
  return found.slice(0, most).map(({rank, ...f}) => f);
}
const graphPane = (() => {
  const KIND_COLOURS = {picture: "#e6c35c", phase: "#6bd68f", coordinates: "#c38bff", polarization: "#ff7fae"};
  const NS = "http://www.w3.org/2000/svg";
  let W, HEAD, THUMB_H, PORTS, ROW, PAD;     // the boxes' geometry: CFG.graph_box (node_graph.BOX)
  let root = null, hint, fitBtn, view, svg, wiresG, boxesG, bar, msg, removeBtn, tidyBtn, lockBtn;
  let findInput, findList = null, findAt = 0, findHits = [];  // the find box (#670): its matches, the one marked
  let fitNext = false;
  let graph = null, state = null, sig = "", places = {}, ports = {}, thumbs = {};
  // selected: the selected boxes' ids, or the selected wire's "instance/input" (wire); pending: the
  // ids a paste made, selected once the graph shows them; pointer: the last pointer in the graph
  let selected = new Set(), wire = null, pending = null, pointer = null, pointerAt = null, pasteInputs = false;
  let busy = false, clicked = null, panned = false;
  // something its card says is wrong: its own error, or its output's, screen's or projector window's
  const wrong = i => { const o = i && i.output; return !!(i && (i.error || o && (o.error || o.screen && o.screen.error || o.projector && o.projector.error))); };
  let rightDrag = null, rightPanned = false;     // a right press panning, and whether the last one moved (#455)
  // added: the box just added from the add menu, chosen (Parameters shows it) once it is drawn (#436)
  let added = null;
  // opened: the Group shown opened, or null (the top level); shown: what is drawn (scene());
  // grouping: the ids just grouped, whose Group is selected once the graph shows it
  let opened = null, shown = {boxes: [], wires: []}, grouping = null, crumb;
  const IN = "group:in", OUT = "group:out";   // an opened Group's In and Out boxes
  const node = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const colour = kind => KIND_COLOURS[kind] || "#8a919c";
  async function edit(edits) {
    msg.textContent = "";
    const r = await api("/api/edit", {edits});
    if (!r.ok) msg.textContent = r.error || "That edit can't apply";
    return r;
  }
  // the view (this window's own, not saved): the graph's coordinates shown at zoom k, shifted by (tx, ty).
  // Zoomed out no further than ZOOM[0], or than Fit needs to show every box (#635), never past ZOOM_FLOOR.
  const ZOOM = [0.25, 3], ZOOM_FLOOR = 0.02;
  // the scrollbars (#635): every box (bounds, graph units, or null) with MARGIN screen px round it,
  // and the view (size: its CSS px, kept by its ResizeObserver and Fit, so a zoom reads no layout)
  const MARGIN = 40, BAR = 10, THUMB = 24;
  let bounds = null, size = {w: 0, h: 0}, bars = null;
  // a box's name: NAME_SIZE graph units, and never under NAME_PX on screen (#406; times the
  // Interface size, as the whole page is)
  const NAME_SIZE = 11, NAME_PX = 10;
  let world, cam = {k: 1, tx: 0, ty: 0}, renaming = null;
  function point(e, of) {                   // a mouse event in the graph's coordinates (of: the svg's own)
    const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
    return p.matrixTransform((of || world).getScreenCTM().inverse());
  }
  // a port's target and a dragged wire's snap (#434), in screen px, so they work at any zoom
  const HIT = 8, SNAP = 20;
  // graph units: a 16 px circle, or the dot's own when zoomed in further (never past SNAP)
  const hitRadius = () => Math.max(5, HIT / cam.k);
  function nearestPort(list, p, radius) {   // of list ([{key, x, y}]) the one nearest p within radius, or null
    let best = null, d = radius;
    for (const q of list) {
      const e = Math.hypot(q.x - p.x, q.y - p.y);
      if (e <= d) { best = q; d = e; }
    }
    return best;
  }
  function boxBounds() {                    // every box drawn, in graph units: {x0, y0, x1, y1}, or null
    if (!shown.boxes.length) return null;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const b of shown.boxes) {
      const p = places[b.id];
      x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x + W); y1 = Math.max(y1, p.y + height(b));
    }
    return {x0, y0, x1, y1};
  }
  // the zoom that fits every box in a vw × vh view, PAD round them (ZOOM[0] in a view too small for PAD)
  const fitZoom = (b, vw, vh) => vw <= 2 * PAD || vh <= 2 * PAD ? ZOOM[0]
    : Math.min((vw - 2 * PAD) / Math.max(1, b.x1 - b.x0), (vh - 2 * PAD) / Math.max(1, b.y1 - b.y0));
  function minZoom() {                      // ZOOM[0], or less when Fit needs less to show every box
    if (!bounds || !size.w || !size.h) return ZOOM[0];
    return Math.max(ZOOM_FLOOR, Math.min(ZOOM[0], fitZoom(bounds, size.w, size.h)));
  }
  // k within the zooms allowed, which always take in the current one: a pan or a scroll keeps the
  // zoom even when fewer boxes, or a bigger view, would need less zooming out now
  const zoomed = k => Math.min(ZOOM[1], Math.max(Math.min(minZoom(), cam.k), k));
  // One scrollbar's reach along an axis of the view (length v): from the boxes' near edge (lo, at
  // the current camera, screen px) to their far edge, MARGIN past each, and the view wherever it is.
  // {a, b, span, track, thumb, at}: null when every box shows.
  function reach(lo, hi, v) {
    const track = v - BAR;
    if ((lo >= 0 && hi <= v) || track < THUMB) return null;     // every box shows, or no room for a bar
    const a = Math.min(0, lo - MARGIN), b = Math.max(v, hi + MARGIN), span = b - a;
    if (span <= v + 0.5) return null;
    const thumb = Math.min(track, Math.max(THUMB, track * v / span));
    return {a, b, span, track, thumb, at: (track - thumb) * -a / (span - v)};
  }
  function showBars() {                     // writes only: a zoom's frame reads no layout
    if (!bars) return;
    const k = cam.k, b = bounds;
    const x = b && size.w ? reach(b.x0 * k + cam.tx, b.x1 * k + cam.tx, size.w) : null;
    const y = b && size.h ? reach(b.y0 * k + cam.ty, b.y1 * k + cam.ty, size.h) : null;
    bars.x = x; bars.y = y;
    bars.h.hidden = !x; bars.v.hidden = !y;
    if (x) Object.assign(bars.h.firstChild.style, {left: x.at + 2 + "px", width: x.thumb - 4 + "px", right: "auto"});
    if (y) Object.assign(bars.v.firstChild.style, {top: y.at + 2 + "px", height: y.thumb - 4 + "px", bottom: "auto"});
  }
  function boundsChanged() { bounds = boxBounds(); showBars(); }
  // a scrollbar (axis "x" or "y"): its thumb dragged moves the view along the boxes; a press on its
  // track pages the view that way; the wheel over it scrolls it
  function makeBar(axis) {
    const bar = el("div", {className: `graph-scroll ${axis === "x" ? "h" : "v"}`, hidden: true,
                           title: "Scroll to the rest of the patch (the wheel zooms over the graph and scrolls here)"});
    const thumb = el("div", {className: "thumb"});
    bar.append(thumb);
    const along = axis === "x" ? "clientX" : "clientY", t = axis === "x" ? "tx" : "ty";
    const moveTo = v => look(cam.k, axis === "x" ? v : cam.tx, axis === "y" ? v : cam.ty);
    // how far the camera may go: the boxes' far edge to their near one, MARGIN past each, or where it is
    const limits = r => [cam[t] - (r.b - (axis === "x" ? size.w : size.h)), cam[t] - r.a];
    const scrollBy = d => {                // d screen px of the view, toward the far edge
      const r = bars[axis];
      if (!r) return;
      const [lo, hi] = limits(r);
      moveTo(Math.min(hi, Math.max(lo, cam[t] - d)));
    };
    bar.addEventListener("mousedown", e => {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      const r = bars[axis];
      if (!r) return;
      if (e.target !== thumb) {             // the track: a view's length that way
        const box = thumb.getBoundingClientRect(), before = e[along] < (axis === "x" ? box.left : box.top);
        return scrollBy((before ? -1 : 1) * (axis === "x" ? size.w : size.h) * 0.9);
      }
      const start = {at: e[along], cam: cam[t]}, [lo, hi] = limits(r);
      const per = (r.span - (axis === "x" ? size.w : size.h)) / Math.max(1, r.track - r.thumb);   // camera px a thumb px
      thumb.classList.add("held");
      const move = m => moveTo(Math.min(hi, Math.max(lo, start.cam - unzoom(m[along] - start.at) * per)));
      const up = () => { thumb.classList.remove("held"); removeEventListener("mousemove", move); removeEventListener("mouseup", up); };
      addEventListener("mousemove", move); addEventListener("mouseup", up);
    });
    bar.addEventListener("wheel", e => {
      if (e.ctrlKey) return;                // a trackpad's pinch: the view's zoom
      e.preventDefault(); e.stopPropagation();
      scrollBy(e.deltaY || e.deltaX);
    }, {passive: false});
    bar.addEventListener("contextmenu", e => e.stopPropagation());
    return bar;
  }
  function look(k, tx, ty) {
    const was = cam.k;
    cam = {k: zoomed(k), tx, ty};
    world.setAttribute("transform", `translate(${cam.tx},${cam.ty}) scale(${cam.k})`);
    const name = Math.max(NAME_SIZE, NAME_PX / cam.k);       // graph units
    svg.style.setProperty("--name-size", name + "px");
    svg.classList.toggle("far", name > NAME_SIZE);
    if (cam.k !== was && boxesG) for (const h of boxesG.querySelectorAll(".port-hit")) h.setAttribute("r", hitRadius());
    if (renaming) renaming.place();
    showBars();
  }
  function zoomAt(e, factor) {              // zoom about the pointer: what is under it stays there
    const at = point(e), on = point(e, svg), k = zoomed(cam.k * factor);
    look(k, on.x - at.x * k, on.y - at.y * k);
  }
  // where a new box of height h goes so its centre is at p (#436): its top-left, in graph units
  const centredAt = (p, h) => [Math.round(p.x - W / 2), Math.round(p.y - h / 2)];
  // whether any of the boxes ([{x, y, h}], graph units) shows in a vw × vh view at cam
  const anyInView = (list, vw, vh) => list.some(b => b.x * cam.k + cam.tx < vw && (b.x + W) * cam.k + cam.tx > 0
                                                  && b.y * cam.k + cam.ty < vh && (b.y + b.h) * cam.k + cam.ty > 0);
  function fitIfLost() {                    // no box in view (a layout change, a resize, #436): Fit
    const vw = view.clientWidth, vh = view.clientHeight;
    if (!graph || !shown.boxes.length || !vw || !vh) return;      // hidden, or nothing to show
    if (!anyInView(shown.boxes.map(b => ({...places[b.id], h: height(b)})), vw, vh)) fitAll();
  }
  function fitAll() {                       // every box in view (no closer than 1:1), however many (#635)
    if (!graph || !shown.boxes.length) return look(1, 0, 0);
    bounds = boxBounds();
    const {x0, y0, x1, y1} = bounds, vw = view.clientWidth, vh = view.clientHeight;
    size = {w: vw, h: vh};
    const kk = zoomed(Math.min(1, fitZoom(bounds, vw, vh)));
    look(kk, (vw - (x1 - x0) * kk) / 2 - x0 * kk, (vh - (y1 - y0) * kk) / 2 - y0 * kk);
  }
  function pan(e) {                         // a drag pans; a left click on the background selects nothing
    const start = {x: e.clientX, y: e.clientY, tx: cam.tx, ty: cam.ty};
    let moved = false;
    if (e.button === 2) rightDrag = {moved: false, menu: null};
    const move = m => {
      const dx = m.clientX - start.x, dy = m.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 3) return;
      moved = true; view.classList.add("panning");
      if (rightDrag) rightDrag.moved = true;
      look(cam.k, start.tx + unzoom(dx), start.ty + unzoom(dy));
    };
    const up = () => {
      removeEventListener("mousemove", move); removeEventListener("mouseup", up);
      view.classList.remove("panning");
      if (e.button === 2) {                 // a right drag pans; a right click still opens the add menu (#455)
        const menu = rightDrag && rightDrag.menu;
        rightDrag = null; rightPanned = moved;
        if (menu && !moved) menu.target.dispatchEvent(new MouseEvent("contextmenu", menu));   // held back from the press (macOS, Linux)
        return;
      }
      if (!moved && e.button === 0 && e.target === svg) chooseNone();
      if (moved || e.target !== svg) {      // an Alt+drag or Alt+click on a box: its click doesn't choose it
        panned = true; setTimeout(() => { panned = false; });
      }
    };
    addEventListener("mousemove", move); addEventListener("mouseup", up);
  }
  function marquee(e, mode) {               // a drag on the background: select the boxes it touches (marqueePick)
    const start = point(e), was = new Set(selected);
    let moved = false;
    const rect = node("rect", {class: "marquee", fill: "rgba(127,127,127,0.15)", stroke: "currentColor",
                               "stroke-dasharray": "4 3", "vector-effect": "non-scaling-stroke"});
    world.append(rect);
    const move = m => {
      const p = point(m);
      if (!moved && Math.hypot(p.x - start.x, p.y - start.y) * cam.k < 3) return;
      moved = true;
      const x0 = Math.min(start.x, p.x), y0 = Math.min(start.y, p.y);
      const x1 = Math.max(start.x, p.x), y1 = Math.max(start.y, p.y);
      Object.entries({x: x0, y: y0, width: x1 - x0, height: y1 - y0}).forEach(([k, v]) => rect.setAttribute(k, v));
      const hit = shown.boxes.filter(b => b.id !== IN && b.id !== OUT).filter(b => {
        const q = places[b.id];
        return q.x < x1 && q.x + W > x0 && q.y < y1 && q.y + height(b) > y0;
      }).map(b => b.id);
      selectBoxes(marqueePick(mode, was, hit));
    };
    const up = () => {
      removeEventListener("mousemove", move); removeEventListener("mouseup", up); rect.remove();
      if (moved) chooseBoxes([...selected]);
      else if (mode === "select") chooseNone();                 // a click on the background
    };
    addEventListener("mousemove", move); addEventListener("mouseup", up);
  }
  // Edit a box's name over its title, and its short label (#581) under it (Tab between them):
  // Enter keeps both, as one step of Undo (an emptied short label: the name shortened), Esc neither.
  function rename(id) {
    const b = graph && shown.boxes.find(b => b.id === id && b.id !== IN && b.id !== OUT);
    const g = b && boxesG.querySelector(`.node[data-id="${CSS.escape(id)}"]`);
    if (!g) return;
    if (renaming) renaming.close();
    const input = el("input", {type: "text", className: "rename", value: b.name, title: `Its id, ${id}, stays its OSC address`});
    const short = el("input", {type: "text", className: "rename short-label", value: b.short_label || "",
                               maxLength: CFG.short_label.most,
                               title: "Short label: what TouchOSC shows of the name where room is tight (emptied: the name shortened)"});
    const place = () => {
      const r = g.querySelector(".head").getBoundingClientRect(), v = view.getBoundingClientRect();
      Object.assign(input.style, {left: unzoom(r.left - v.left) + "px", top: unzoom(r.top - v.top) + "px",
                                  width: unzoom(r.width) + "px", height: unzoom(r.height) + "px"});
      Object.assign(short.style, {left: unzoom(r.left - v.left) + "px", top: unzoom(r.bottom - v.top) + "px",
                                  width: unzoom(r.width * 0.6) + "px", height: unzoom(r.height) + "px"});
    };
    // once only: removing the focused input fires its blur, which closes too
    let closed = false;
    const close = () => { if (closed) return; closed = true; renaming = null; input.remove(); short.remove(); };
    const keep = () => {
      const edits = [];
      if (input.value !== b.name) edits.push({op: "rename", id, name: input.value});
      const text = short.value.trim();
      if (text !== (b.short_label || "") && (text || b.short_label_own)) edits.push({op: "short_label", id, short_label: text});
      close();
      if (edits.length) edit(edits);
    };
    for (const box of [input, short]) {
      box.onkeydown = e => {
        e.stopPropagation();
        if (e.key === "Enter") keep();
        else if (e.key === "Escape") close();
      };
      box.onblur = e => { if (e.relatedTarget !== input && e.relatedTarget !== short) close(); };
      box.onmousedown = e => e.stopPropagation();
    }
    renaming = {close, place};
    view.append(input, short);
    place();
    input.focus(); input.select();
  }
  const samePlace = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  async function tidy() {                   // one undo step (Ctrl+Z puts every box back)
    msg.textContent = "";
    const was = graph ? graph.instances : [];
    const r = await api("/api/graph/tidy", {});
    if (!r.ok) { msg.textContent = r.error || "Can't tidy"; return; }
    if (was.every(b => samePlace(b.position, r.positions[b.id]))) return fitAll();     // already tidy: nothing moves
    fitNext = true;                         // when the tidied graph arrives
  }
  function showLock(lock) {
    const live = ((lock && lock.on_air) || []).join(", "), locked = !!(lock && lock.locked);
    setHidden(lockBtn, !live);
    lockBtn.classList.toggle("locked", locked);
    setText(lockBtn, locked ? "On air: unlock editing" : "Editing on air: lock");
    setTitle(lockBtn, locked ? `${lock.why}. An edit can hold the picture for a moment. It locks again next time an Output goes on air`
                             : `${live}: edits change what is on air, and can hold the picture for a moment. Click to lock editing`);
  }
  const undo = () => edit([{op: "undo"}]);  // the host's history: what Edit > Undo names
  const redo = () => edit([{op: "redo"}]);
  function make() {
    ({width: W, head: HEAD, thumb: THUMB_H, ports: PORTS, row: ROW, pad: PAD} = CFG.graph_box);
    root = el("div", {id: "graph"});
    bar = el("div", {className: "graph-bar"});
    removeBtn = el("button", {className: "small", textContent: "Remove", title: "Remove the selected boxes or wire (Delete)"});
    removeBtn.onclick = removeSelected;
    const legend = el("span", {className: "legend"});
    for (const [kind, c] of Object.entries(KIND_COLOURS)) {
      const dot = el("i"); dot.style.background = c;
      legend.append(dot, kind[0].toUpperCase() + kind.slice(1));
    }
    msg = el("span", {className: "msg"});
    fitBtn = el("button", {className: "small", textContent: "Fit"});
    fitBtn.onclick = fitAll;
    hint = el("span", {className: "legend hint"});
    tidyBtn = el("button", {className: "small", textContent: "Tidy", title: CFG.graph_tidy_tip});
    tidyBtn.onclick = tidy;
    lockBtn = el("button", {className: "small edit-lock", hidden: true});       // on air only (edit_lock.py)
    lockBtn.onclick = async () => {
      msg.textContent = "";
      const r = await api("/api/edit_lock", {locked: !lockBtn.classList.contains("locked")});
      if (r.ok) showLock(r.edit_lock); else msg.textContent = r.error || "That didn't work";
    };
    crumb = el("span", {className: "crumb breadcrumb", hidden: true});
    findInput = el("input", {type: "search", className: "graph-find", placeholder: "Find a box…",
                             title: "Find a box by its name or its module's, inside Groups too: pick one to open its Group "
                                    + "and bring it into view (↑ ↓ and Enter pick)"});
    findInput.addEventListener("input", showFound);
    findInput.addEventListener("focus", showFound);
    findInput.addEventListener("blur", () => setTimeout(closeFound, 150));    // a click on a match lands first
    findInput.addEventListener("keydown", findKey);
    bar.append(crumb, lockBtn, removeBtn, fitBtn, tidyBtn, findInput, hint, legend, msg);
    view = el("div", {className: "graph-view", tabIndex: 0});
    svg = node("svg", {width: "100%", height: "100%"});
    world = node("g", {});
    wiresG = node("g", {}); boxesG = node("g", {});
    world.append(wiresG, boxesG);
    svg.append(world);
    bars = {h: makeBar("x"), v: makeBar("y"), x: null, y: null};
    view.append(svg, bars.h, bars.v);
    new ResizeObserver(entries => {                 // moved to another tile or window, or resized
      const r = entries[entries.length - 1].contentRect;
      size = {w: r.width, h: r.height};
      fitIfLost(); showBars();
    }).observe(view);
    // A wheel or trackpad sends many events a frame: they gather into one zoom a frame, since each
    // zoom reads the pointer's place (layout), which on a big patch's page costs a relayout.
    let wheel = null;
    view.addEventListener("wheel", e => {
      e.preventDefault();
      if (wheelDoes(e, mouseNav) === "pan") {     // Mouse navigation's Wheel: Pan (#455)
        const [dx, dy] = wheelPan(e);
        return look(cam.k, cam.tx + unzoom(dx), cam.ty + unzoom(dy));
      }
      const factor = Math.exp(-e.deltaY * 0.0015);
      if (wheel) { wheel.factor *= factor; wheel.e = e; return; }
      wheel = {e, factor};
      requestAnimationFrame(() => {
        const w = wheel; wheel = null;
        if (view.isConnected && world.getScreenCTM()) zoomAt(w.e, w.factor);   // not moved or hidden since
      });
    }, {passive: false});
    view.addEventListener("mousedown", e => { if (e.target !== view.querySelector(".rename")) view.focus({preventScroll: true}); });
    graphKeys();
    root.append(bar, view);
    view.addEventListener("contextmenu", e => {
      if (e.button === 0 && e.ctrlKey) return e.preventDefault();      // a Mac's Ctrl+click: Ctrl+drag takes out (#260)
      if (!graph || !(e.target === svg || e.target.classList.contains("hit"))) return;
      e.preventDefault();
      addMenu(e);
    });
    // Pan: Middle-drag + Right-drag (#455), before any box's or wire's own menu: a contextmenu
    // that comes with a right press (macOS, Linux) waits for its release, shown then only if it
    // didn't pan; after a right drag that panned (Windows: the menu comes after the release) none
    view.addEventListener("contextmenu", e => {
      if (rightPanned) { rightPanned = false; e.preventDefault(); e.stopPropagation(); return; }
      if (!rightDrag) return;
      e.preventDefault(); e.stopPropagation();
      rightDrag.menu = {bubbles: true, cancelable: true, button: 2, clientX: e.clientX, clientY: e.clientY, target: e.target};
    }, true);
    view.addEventListener("dragover", e => {
      if (graph && e.dataTransfer.types.includes(MODULE_DRAG)) {   // a shader from the Shader manager (#472)
        e.preventDefault(); e.dataTransfer.dropEffect = "copy";
      }
      if (graph && e.dataTransfer.types.includes(GROUP_DRAG)) {
        e.preventDefault(); e.dataTransfer.dropEffect = "copy";
        const t = groupDrop(e.target);
        markSwap(t && t.swap ? e.target.closest(".node.group-box") : null);
      }
    });
    view.addEventListener("dragleave", e => { if (e.target === view) markSwap(null); });
    document.addEventListener("dragend", () => markSwap(null));
    view.addEventListener("drop", e => {    // a shader from the Shader manager: its box at the drop, onto a wire dropped on
      const module = e.dataTransfer.getData(MODULE_DRAG);
      if (!module || !graph) return;
      e.preventDefault();
      addModule(module, point(e), wireAt(e.target));
    });
    view.addEventListener("drop", e => {    // a Group from the Group library pane
      const name = e.dataTransfer.getData(GROUP_DRAG);
      if (!name || !graph) return;
      e.preventDefault();
      const p = point(e), target = groupDrop(e.target, e.shiftKey);
      markSwap(null);
      if (target === null) return say("Drop a Group on the canvas, a wire, an input port or a Group");
      if (target.swap) return swapGroup(target.swap, name).then(r => say(r.ok ? "" : r.error));
      placeGroup(name, [Math.round(p.x), Math.round(p.y)], target);
    });
    // a drag (#260): middle or Alt pans anywhere, so it's caught before the box, port or wire under
    // it, which leave a press this took (defaultPrevented); it goes on up, so an open menu closes
    view.addEventListener("mousedown", e => {
      if (e.target === view.querySelector(".rename") || e.target.closest(".graph-scroll")) return;   // a scrollbar's own
      rightPanned = false;
      const how = graphDrag(e, e.target === svg, mouseNav);
      if (!how) return;
      e.preventDefault();
      if (how === "pan") pan(e); else marquee(e, how);
    }, true);
    view.addEventListener("click", e => { if (panned) { panned = false; e.stopPropagation(); } }, true);
    view.addEventListener("mousemove", e => { pointer = point(e); pointerAt = {clientX: e.clientX, clientY: e.clientY}; });
    view.addEventListener("mouseleave", e => {     // not onto the add menu shown over it: Tab opens the next one there too
      if (e.relatedTarget && e.relatedTarget.closest && e.relatedTarget.closest(".menu")) return;
      pointer = null; pointerAt = null;
    });
    document.addEventListener("paste", e => {
      if (document.activeElement !== view) return;
      e.preventDefault();
      pasteText(e.clipboardData ? e.clipboardData.getData("text/plain") : "", pasteInputs);
      pasteInputs = false;
    });
    $("parked").append(root);               // a pane: tiles places it
  }
  // The pane's keys (keys.py's Node graph scope): while the focus is inside the pane; the view's
  // own (Tab, Esc, F, the clipboard's, Select all, Group) while the view itself has it, not a
  // button of the bar. A handler's false leaves the key alone (Esc outside a Group).
  function graphKeys() {
    keyBindings.pane("node_graph", root);
    const inView = e => view.contains(e.target);
    keyBindings.on("graph_open", e => {     // the selected Group opens, else the add menu at the pointer, ready to type (#435)
      if (!inView(e)) return false;
      if (selected.size === 1 && groupById([...selected][0])) openGroup([...selected][0]);
      else if (graph) addMenuAtPointer();
      else return false;
    });
    keyBindings.on("graph_leave", e => { if (!inView(e) || !opened) return false; openGroup(null); });
    keyBindings.on("graph_fit", e => { if (!inView(e)) return false; fitAll(); });
    keyBindings.on("graph_find", () => { findInput.focus(); findInput.select(); });
    keyBindings.on("graph_undo", () => { undo(); });       // the pane's own (a Mapping's are its pane's)
    keyBindings.on("graph_redo", () => { redo(); });
    keyBindings.on("delete_selected", () => { if (!selected.size && !wire) return false; removeSelected(); });
    keyBindings.on("graph_bypass", () => { if (!selected.size) return false; bypassSelected(); });   // #397: in and out with one key
    keyBindings.on("graph_copy", e => { if (!inView(e)) return false; copySelected(); });
    keyBindings.on("graph_duplicate", e => { if (!inView(e)) return false; duplicateSelected(); });
    keyBindings.on("graph_select_all", e => {
      if (!inView(e)) return false;
      selectBoxes(shown.boxes.filter(b => b.id !== IN && b.id !== OUT).map(b => b.id));
    });
    keyBindings.on("graph_group", e => { if (!inView(e)) return false; groupSelected(); });
    keyBindings.on("graph_ungroup", e => { if (!inView(e)) return false; ungroupSelected(); });
    // the paste event that follows reads the clipboard
    keyBindings.on("graph_paste", e => { if (!inView(e)) return false; pasteInputs = false; }, {keepDefault: true});
    keyBindings.on("graph_paste_inputs", e => { if (!inView(e)) return false; pasteInputs = true; }, {keepDefault: true});
  }
  // The first line of every right-click menu while a Group is open: out of it again (as Esc and the breadcrumb)
  const wayBack = () => opened ? [{label: "Back to the patch", title: "Close this Group and show the whole patch (Esc)",
                                   fn: () => openGroup(null)}, {separator: true}] : [];
  // Right-click on the canvas: the modules by group (node_graph.add_menu: Shaders by kind, their
  // folders nested), then the Group library's Groups; the one picked is added where the click was,
  // or onto the wire clicked (main input to main output; a Group's first input and output port),
  // its box centred on the click and selected, Parameters showing it (#436).
  function addMenu(e, back = wayBack()) {
    const p = point(e), wire = wireAt(e.target);
    // (dataset.to is the patch's own wire: one drawn to a Group port is the member's)
    const add = module => addModule(module, p, wire);
    const at = [Math.round(p.x), Math.round(p.y)];
    const items = list => list.map(it => it.module ? {label: it.label, title: it.title, favorite: it.favorite, search: it.search,
                                                      fn: () => add(it.module)}
                                         : it.library_group ? {label: it.label, title: it.title,     // a library Group
                                                               fn: () => placeGroup(it.library_group, at, wire ? {on: wire} : {})}
                                         : it.items ? {...it, items: items(it.items)} : it);
    menubar.popup([...back, ...items(graph.menu || [])], e.clientX, e.clientY, {search: true});
  }
  // Tab's add menu (#435): where the pointer is over the view, else its middle; onto the wire under
  // it, as a right-click there would
  function addMenuAtPointer() {
    const r = view.getBoundingClientRect();
    const at = pointerAt || {clientX: r.left + r.width / 2, clientY: r.top + r.height / 2};
    const under = document.elementFromPoint(at.clientX, at.clientY);
    addMenu({...at, target: under && under.classList.contains("hit") ? under : svg}, []);     // it only adds: Tab, then Enter
  }
  // a module's new box centred on p (graph units), onto `wire` ([instance, input]) if given: the
  // add menu's, the Shader manager's Add and its drop (#472)
  function addModule(module, p, wire) {
    const m = (graph.modules || []).find(m => m.id === module);
    const instance = {module, position: centredAt(p, m && m.height ? m.height : height({inputs: [], outputs: [], fields: []}))};
    const inside = opened ? {group: opened} : {};     // added inside the opened Group: it joins it
    const was = [...selected].join("\n");            // a box clicked meanwhile keeps the selection
    return edit([wire ? {op: "insert_instance", instance, on: wire, ...inside} : {op: "add_instance", instance, ...inside}])
      .then(r => { if (r.ok && r.added && r.added.length === 1 && [...selected].join("\n") === was) chooseAdded(r.added[0]); return r; });
  }
  // the patch's wire ([instance, input]) element t is the target of, or null: a held row's is none
  const wireAt = t => t.classList.contains("hit") && !t.classList.contains("held") ? t.dataset.to.split("/") : null;
  function height(b) { return HEAD + THUMB_H + PORTS + Math.max(b.inputs.length + b.fields.length, b.outputs.length, 1) * ROW; }
  const key = (id, port, dir) => `${id}/${port}/${dir}`;
  function at(k) { const p = ports[k]; return p ? {x: places[p.id].x + p.dx, y: places[p.id].y + p.dy} : null; }
  const spot = k => ({key: k, ...at(k)});
  function curve(a, b) {
    const d = Math.max(40, Math.abs(b.x - a.x) / 2);
    return `M${a.x},${a.y} C${a.x + d},${a.y} ${b.x - d},${b.y} ${b.x},${b.y}`;
  }
  function drawWires() {
    wiresG.textContent = "";
    for (const w of shown.wires) {
      const a = at(key(w.from[0], w.from[1], "out")), b = at(key(w.to[0], w.to[1], "in"));
      if (!a || !b) continue;
      const to = w.real.to.join("/"), d = curve(a, b);       // the patch's own wire: what an edit names
      const path = node("path", {d, class: "wire" + (w.feedback ? " feedback" : ""), stroke: colour(w.kind)});
      if (w.feedback) path.setAttribute("stroke-dasharray", "6 4");
      path.dataset.kind = w.kind; path.dataset.to = to;
      if (wire === to) path.classList.add("selected");
      const hit = node("path", {d, class: w.held ? "hit held" : "hit"});     // held: no wire to drop things onto
      hit.dataset.to = to;
      hit.onmousedown = e => { if (e.defaultPrevented) return; e.stopPropagation(); select({wire: to}); };
      wiresG.append(path, hit);
    }
    const fields = new Set(shown.wires.map(w => key(w.to[0], w.to[1], "in")));
    boxesG.querySelectorAll(".port.field").forEach(c => {
      const w = shown.wires.find(w => key(w.to[0], w.to[1], "in") === c.dataset.key);
      c.setAttribute("fill", fields.has(c.dataset.key) && w ? colour(w.kind) : "none");
    });
  }
  function addPort(g, b, dir, p, x, y, field) {
    const k = key(b.id, p.id, dir);
    ports[k] = {id: b.id, dx: x, dy: y, kind: p.kind};
    const c = node("circle", {cx: x, cy: y, r: field ? 3.5 : 5, class: "port" + (field ? " field" : ""),
                              fill: field ? "none" : colour(p.kind)});
    c.dataset.key = k; c.dataset.dir = dir;
    // the dot stays small; around it a bigger target (#434), which takes its pointer
    const hit = node("circle", {cx: x, cy: y, r: hitRadius(), class: "port-hit"});
    hit.dataset.key = k; hit.dataset.dir = dir;
    const t = node("title", {});
    t.textContent = `${p.name || p.id}${field ? " (field-driven)" : " · " + p.kind}${p.inner ? " (" + p.inner + ")" : ""}`;
    hit.append(t);
    const label = node("text", {x: dir === "in" ? x + 8 : x - 8, y: y + 3.5, class: "port-name",
                                "text-anchor": dir === "in" ? "start" : "end"});
    const said = (p.name || p.id).replace(/_/g, " ");
    label.textContent = b.id === IN && said.length > 24 ? `${said.slice(0, 23)}…` : said;      // the tip has it whole
    hit.onmousedown = e => {                // targets overlap when zoomed out: the box's port nearest the pointer
      if (e.button !== 0 || e.defaultPrevented || b.id === OUT) return;
      const own = Object.keys(ports).filter(q => ports[q].id === b.id && q.endsWith(`/${dir}`));
      const near = nearestPort(own.map(spot), point(e), hitRadius()), from = near ? near.key : k;
      if (dir === "in" && !shown.wires.some(w => key(w.to[0], w.to[1], "in") === from)) return;  // no wire to pick up: the box's press
      e.stopPropagation(); e.preventDefault();
      if (b.id === IN && !real(IN, from.split("/")[1], "out")) return say("Nothing outside the Group is wired into this input yet: wire it at the top level (Esc)");
      dragWire(from, dir, e);
    };
    const router = dir === "in" && !b.members && (STATE.instances || []).find(i => i.id === b.id && i.inputs);
    if (router && router.inputs.includes(p.id)) hit.addEventListener("contextmenu", e => {   // a Bus router input
      e.preventDefault(); e.stopPropagation();
      menubar.popup([...wayBack(), {label: "Save chain to library…", title: "Group the chain wired into this input (unless it is a "
        + "Group) and keep it in the Group library", fn: () => saveChain(b.id, p.id).then(r => r && say(r.ok ? "" : r.error))}],
        e.clientX, e.clientY);
    });
    g.append(c, label, hit);
  }
  function drawBox(b) {
    const p = places[b.id], h = height(b);
    const g = node("g", {class: "node", transform: `translate(${p.x},${p.y})`});
    g.dataset.id = b.id;
    if (selected.has(b.id)) g.classList.add("selected");
    if (graph.categories && graph.categories[b.category]) g.style.setProperty("--category", graph.categories[b.category]);
    const edge = b.id === IN || b.id === OUT;
    if (b.members) g.classList.add("group-box");
    if (edge) g.classList.add("group-edge");
    g.dataset.thumb = b.thumb || b.id;      // a Group shows its first output's picture
    g.append(node("rect", {class: "frame", width: W, height: h, rx: 5}));
    g.append(node("rect", {class: "tally", x: 3, y: 1, width: W - 6, height: 4, rx: 2}));    // on air / previewed (#396)
    const head = node("rect", {class: "head", width: W, height: HEAD, fill: "transparent"});
    const title = node("text", {x: b.members ? 20 : 7, y: 2, class: "name"}); title.textContent = b.name;
    // a grown name may run on into the gap beside its box, no further
    const clip = node("svg", {width: W + (CFG.graph_box.gap_x || 0) - 10, height: h, overflow: "hidden"});
    clip.append(title);
    if (b.members) {                        // the Group badge: two stacked boxes
      g.append(node("rect", {class: "badge", x: 6, y: 5, width: 8, height: 7, rx: 1, opacity: 0.5}),
               node("rect", {class: "badge", x: 8, y: 8, width: 8, height: 7, rx: 1}));
    }
    const module = node("text", {x: W - 7, y: 14, class: "module", "text-anchor": "end"}); module.textContent = b.module;
    const tw = THUMB_H * 16 / 9;
    const img = node("image", {x: (W - tw) / 2, y: HEAD, width: tw, height: THUMB_H, preserveAspectRatio: "xMidYMid meet"});
    const badge = node("text", {class: "bypass-badge", x: W / 2, y: HEAD + THUMB_H / 2 + 5, "text-anchor": "middle"});
    badge.textContent = "BYPASSED";
    const tip = node("title", {});
    tip.textContent = edge ? `${b.name}: the Group's ${b.id === IN ? "inputs, from outside" : "outputs, to outside"}`
      : `${b.name} (id ${b.id}): double-click to rename` + (b.members ? "; double-click the box to open it" : "");
    head.append(tip);
    if (!edge) head.addEventListener("dblclick", e => { e.stopPropagation(); rename(b.id); });
    if (b.members) g.addEventListener("dblclick", e => { if (!e.target.classList.contains("port-hit")) openGroup(b.id); });
    if (b.members) g.addEventListener("contextmenu", e => { e.preventDefault(); e.stopPropagation(); groupMenu(e, b); });
    else if (!edge) g.addEventListener("contextmenu", e => {      // an instance's box: its values (#144),
      const inst = (state && state.instances || []).find(i => i.id === b.id);   // a pasted shader's Edit code… (#404)
      if (!inst) return;
      e.preventDefault(); e.stopPropagation();
      const told = r => say(r && r.ok === false ? r.error : (r && r.message) || "");
      menubar.popup([...wayBack(), ...settingsItems(inst, told), {separator: true}, ...valuesItems(inst, told),
                     ...(inst.pasted ? [{separator: true}, {label: "Edit code…", title: "Open its code in the Paste Shadertoy shader dialog",
                                         fn: () => menubar.editShaderCode(b.id)}] : [])], e.clientX, e.clientY);
    });
    if (edge) g.addEventListener("contextmenu", e => { e.preventDefault(); e.stopPropagation(); menubar.popup(wayBack().slice(0, 1), e.clientX, e.clientY); });
    g.append(head, module, img, badge, clip);
    let y = HEAD + THUMB_H + PORTS + ROW / 2;
    for (const port of b.inputs) { addPort(g, b, "in", port, 0, y, false); y += ROW; }
    for (const port of b.fields) { addPort(g, b, "in", port, 0, y, true); y += ROW; }
    y = HEAD + THUMB_H + PORTS + ROW / 2;
    for (const port of b.outputs) { addPort(g, b, "out", port, W, y, false); y += ROW; }
    g.onmousedown = e => { if (e.button === 0 && !e.defaultPrevented && !edge) moveBox(e, b, g); };
    g.addEventListener("click", e => {
      if (edge) return;
      if (g.dataset.moved) { delete g.dataset.moved; return; }
      const mode = selectMode(e, mouseNav);  // add it to the selection, or take it out (#455)
      if (mode) return chooseBoxes(clickPick(mode, selected, b.id));
      choose(b.id);
    });
    boxesG.append(g);
  }
  // What a wire's outside end is called in an opened Group's In box: a Matrix output's own label, else
  // its box's name, with the output's where the box has several (its Picture needs none).
  function sourceName([id, port]) {
    const b = graph.instances.find(b => b.id === id), inst = (state && state.instances || []).find(i => i.id === id);
    const label = inst && inst.matrix && inst.matrix.outputs.find(o => o.id === port && o.named);
    if (label) return label.label;
    const out = b && b.outputs.length > 1 && port !== "picture" && b.outputs.find(p => p.id === port);
    return !b ? `${id} ${port}` : out ? `${b.name}: ${out.name || out.id}` : b.name;
  }
  // A Group's held sources (groups.py) that no wire carries into it, as rows of its box's inputs.
  const heldRows = g => (g.held || [])
    .filter(h => !graph.wires.some(w => g.members.includes(w.to[0]) && w.from.join("/") === h.from.join("/")))
    .map(h => ({id: h.from.join("."), kind: h.kind, name: sourceName(h.from), from: h.from, inner: "waiting: open the Group to wire it"}));
  // An opened Group's In box: one point per source wired in from outside or held on it (from), however
  // many members it feeds (into: "member/port"), and any number of wires can be dragged from it. A Group
  // port nothing is wired into yet has a point under its own name; one fed from inside the Group has none.
  function pointsIn(g) {
    const points = new Map();
    for (const p of g.inputs) {
      const to = p.port.join("/"), w = graph.wires.find(w => w.to.join("/") === to);
      if (w && g.members.includes(w.from[0])) continue;
      const id = w ? w.from.join(".") : p.id;
      if (!points.has(id)) points.set(id, {id, kind: p.kind, name: w ? sourceName(w.from) : p.name, from: w ? w.from : null, into: [], inners: []});
      points.get(id).into.push(to);
      points.get(id).inners.push(p.inner);
    }
    for (const h of heldRows(g)) if (!points.has(h.id)) points.set(h.id, {...h, into: [], inners: []});
    return [...points.values()].map(p => ({...p, inner: p.inners.length ? `into ${p.inners.join(", ")}` : "waiting"}));
  }
  // What the pane draws: at the top level each Group is one box, its members hidden, and the wires
  // crossing its edge drawn to its Group ports (node_graph.top_level); an opened Group shows only
  // its members, with an In box (pointsIn: the sources outside) on their left and an Out
  // box (its outputs) on their right. Each wire drawn keeps the patch's own (real), which edits name.
  const groupById = id => (graph && graph.groups || []).find(g => g.id === id) || null;
  function scene() {
    const groups = graph.groups || [];
    const g = opened ? groupById(opened) : null;
    if (opened && !g) opened = null;        // ungrouped, undone or removed: back to the top level
    const inside = {}, portOf = {};          // member -> its Group; "member/port/dir" -> the end drawn
    for (const x of groups) for (const m of x.members) inside[m] = x.id;
    let boxes;
    if (g) {
      boxes = graph.instances.filter(b => inside[b.id] === g.id);
      const xs = boxes.map(b => b.place[0]), ys = boxes.map(b => b.place[1]);
      const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), gap = CFG.graph_box.gap_x;
      const points = pointsIn(g);
      boxes.push({id: IN, name: "In", module: g.name, inputs: [], outputs: points, fields: [], place: [x0 - W - gap, y0]},
                 {id: OUT, name: "Out", module: g.name, inputs: g.outputs, outputs: [], fields: [], place: [x1 + W + gap, y0]});
      for (const p of points) for (const to of p.into) portOf[`${to}/in`] = [IN, p.id];
      for (const p of g.outputs) portOf[`${p.port.join("/")}/out`] = [OUT, p.id];
    } else {
      boxes = graph.instances.filter(b => !inside[b.id]);
      for (const x of groups) {
        boxes.push({id: x.id, name: x.name, module: "Group", inputs: [...x.inputs, ...heldRows(x)], outputs: x.outputs, fields: [],
                    place: x.place, members: x.members, thumb: x.thumb,
                    short_label: x.short_label, short_label_own: x.short_label_own});
        for (const p of x.inputs) portOf[`${p.port.join("/")}/in`] = [x.id, p.id];
        for (const p of x.outputs) portOf[`${p.port.join("/")}/out`] = [x.id, p.id];
      }
    }
    const wires = [], once = new Set();
    for (const w of graph.wires) {
      let from = w.from, to = w.to;
      const fg = inside[w.from[0]], tg = inside[w.to[0]];
      if (g) {
        if (fg !== g.id && tg !== g.id) continue;
        if (fg !== g.id) from = portOf[`${w.to.join("/")}/in`];          // from outside: from the In box
        if (tg !== g.id) {                                               // out: to the Out box, once
          to = portOf[`${w.from.join("/")}/out`];
          if (!to || once.has(to.join("/"))) continue;
          once.add(to.join("/"));
        }
      } else {
        if (fg && fg === tg) continue;                                   // inside a Group
        if (fg) from = portOf[`${w.from.join("/")}/out`];
        if (tg) to = portOf[`${w.to.join("/")}/in`];
      }
      if (from && to) wires.push({...w, from, to, real: w});
    }
    for (const b of boxes) for (const p of b.members ? b.inputs : []) {      // the held rows' own wires
      if (!p.from) continue;
      const from = inside[p.from[0]] ? portOf[`${p.from.join("/")}/out`] : p.from, to = [b.id, p.id];
      if (from) wires.push({from, to, kind: p.kind, real: {from: p.from, to}, held: {group: b.id, from: p.from}});
    }
    return {boxes, wires};
  }
  function real(id, port, dir) {            // a drawn port's own end in the patch: a Group port's member port
    if (id === IN && dir === "out") {               // a point of In: the source outside it stands for
      const box = shown.boxes.find(b => b.id === IN), p = box && box.outputs.find(p => p.id === port);
      return p ? p.from : null;
    }
    if (id === IN || id === OUT) return null;      // Out stands for the outside: wire it at the top level
    const g = groupById(id);
    if (!g) return [id, port];
    const p = (dir === "in" ? g.inputs : g.outputs).find(p => p.id === port);
    return p ? p.port : null;
  }
  function showCrumb() {                    // Patch › Group 1 while one is opened
    crumb.textContent = "";
    const g = opened && groupById(opened);
    crumb.hidden = !g;
    if (!g) return;
    const top = el("button", {className: "small", textContent: "Patch", title: "Back to the whole patch (Esc)"});
    top.onclick = () => openGroup(null);
    crumb.append(top, ` › ${g.name}`);
  }
  // The find box (#670): its matches listed under it, as a menu's items: name, then the Group it is in
  function showFound() {
    findHits = findBoxes(graph, findInput.value);
    findAt = 0;
    if (!findHits.length) return closeFound();
    if (!findList) {
      findList = el("ul", {className: "menu graph-find-list", role: "menu"});
      findList.addEventListener("mousedown", e => e.preventDefault());       // the input keeps the focus
      document.body.append(findList);
    }
    findList.textContent = "";
    findHits.forEach((f, i) => {
      const li = el("li", {role: "menuitem", title: `${f.name} (${f.module}, ${f.id})`});
      li.append(el("span", {className: "label", textContent: f.name}),
                el("span", {className: "key", textContent: f.group ? `in ${f.group_name}` : f.module === "Group" ? "Group" : "Patch"}));
      li.onmouseenter = () => markFound(i);
      li.onclick = () => pickFound(f);
      findList.append(li);
    });
    const r = findInput.getBoundingClientRect();
    Object.assign(findList.style, {left: r.left + "px", top: r.bottom + 2 + "px"});
    markFound(0);
  }
  function markFound(i) {
    findAt = i;
    if (!findList) return;
    [...findList.children].forEach((li, j) => li.classList.toggle("active", j === i));
    const li = findList.children[i];
    if (li) li.scrollIntoView({block: "nearest"});
  }
  function closeFound() { if (findList) { findList.remove(); findList = null; } findHits = []; }
  function findKey(e) {
    e.stopPropagation();                    // the graph's keys (Delete, B, F...) stay out of the box
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (findHits.length) markFound((findAt + (e.key === "ArrowDown" ? 1 : findHits.length - 1)) % findHits.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (findHits[findAt]) pickFound(findHits[findAt]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      findInput.value = ""; closeFound(); view.focus({preventScroll: true});
    }
  }
  // a match picked: its Group opened (or the top level), the box chosen as a click would and brought
  // to the middle of the view, near enough to read
  function pickFound(f) {
    closeFound();
    say("");
    if (!graph) return;
    if (opened !== f.group) openGroup(f.group);
    if (!places[f.id]) return say(`${f.name} isn't drawn on the graph`);
    choose(f.id);
    const q = places[f.id], b = shown.boxes.find(b => b.id === f.id), h = b ? height(b) : HEAD;
    const vw = view.clientWidth, vh = view.clientHeight, k = zoomed(Math.max(cam.k, 1));
    look(k, vw / 2 - (q.x + W / 2) * k, vh / 2 - (q.y + h / 2) * k);
    view.focus({preventScroll: true});
  }
  function openGroup(id) {                  // a Group's inside, or (null) the top level, fitted
    opened = id && groupById(id) ? id : null;
    selected = new Set(); wire = null; sig = ""; added = null;
    if (state) update(state);
    fitAll();
    view.focus({preventScroll: true});
  }
  function groupSelected() {                // Ctrl+G: the selection becomes a Group (one undo step)
    const ids = [...selected];
    if (!ids.length) return say("Select boxes to group");
    if (ids.some(groupById)) return say("A Group can't go inside another Group yet");
    grouping = ids;
    edit([{op: "group", ids}]).then(r => { if (!r.ok) grouping = null; });
  }
  function ungroupSelected() {              // Ctrl+Shift+G: the selected Groups (or the opened one) ungrouped
    const ids = [...selected].filter(groupById);
    if (!ids.length && opened) ids.push(opened);
    if (!ids.length) return say("Select a Group to ungroup");
    const members = ids.flatMap(id => groupById(id).members);
    edit(ids.map(id => ({op: "ungroup", id}))).then(r => { if (r.ok) { opened = null; pending = members; } });
  }
  // The Group library (#244, group_library.py): right-click a Group > Save to Group library; a
  // library Group is placed from the add menu or dropped from the Group library pane: on the
  // canvas, onto a wire (wired through) or onto an input port (its first output feeds it).
  function groupMenu(e, b) {
    const library = STATE.group_library || [];
    menubar.popup([{label: "Open", fn: () => openGroup(b.id)},
                   {label: "Save to Group library…", title: "Keep it in the Group library, to add to any patch",
                    fn: () => saveGroup(b.id)},
                   {label: "Swap with", enabled: library.length > 0,
                    title: "Its inside becomes the library Group's: it keeps its name, wires and Controls' addresses",
                    items: library.map(g => ({label: g.name, title: g.description || g.name,
                                              fn: () => swapGroup(b.id, g.name).then(r => say(r.ok ? "" : r.error))}))},
                   {label: "Ungroup", fn: () => edit([{op: "ungroup", id: b.id}])}], e.clientX, e.clientY);
  }
  async function saveGroup(id) {
    const g = groupById(id);
    if (!g) return say("Select a Group to save to the Group library");
    const name = prompt("Save the Group to the Group library as (Folder/Name puts it in a folder):",
                        (g.library && g.library.name) || g.name);
    if (name === null || !name.trim()) return;
    const saved = ((STATE && STATE.group_library) || []).find(x => x.name.toLowerCase() === name.trim().toLowerCase());
    const description = prompt("A line about it, for its tooltip (optional):", saved && !saved.builtin ? saved.description : "");
    if (description === null) return;
    const body = {action: "save", group: id, name, description};
    let r = await api("/api/groups", body);
    if (r.ok === false && r.exists) {
      if (!confirm(`There is a Group called "${r.exists}" in the Group library already. Replace it?`)) return;
      r = await api("/api/groups", {...body, replace: true});
    }
    say(r.ok ? `Saved to the Group library as ${r.name}` : (r.error || "Can't save that Group"));
  }
  let swapMarked = null;                    // the Group box a dragged library Group would swap
  function markSwap(g) {
    if (g === swapMarked) return;
    if (swapMarked) swapMarked.classList.remove("swapover");
    swapMarked = g;
    if (g) g.classList.add("swapover");
  }
  async function placeGroup(name, at, target) {     // target: {on: a wire's [instance, input]} or {into: an input}
    pasted(await api("/api/groups", {action: "place", name, at, ...(target || {})}));
  }
  // where a dragged library Group lands: {} the canvas, {on}, {into}, {swap}, or null; onto a
  // Router's wired input or its box, its lowest free input unless `replace` (Shift; #717)
  function groupDrop(t, replace) {
    if (wireAt(t)) return {on: wireAt(t)};
    const box = t.closest && t.closest(".node.group-box");
    if (box && !t.classList.contains("port-hit")) return {swap: box.dataset.id};   // onto a Group: Swap
    if (!(t.classList.contains("port-hit") && t.dataset.dir === "in")) {
      const onto = boxUnder(t), into = onto && dropTarget(onto[0], null, replace);
      return into ? {into} : {};
    }
    const [id, port] = t.dataset.key.split("/");
    if (id === IN || id === OUT) return null;
    const g = groupById(id);
    const p = g ? g.inputs.find(p => p.id === port) : null;   // a Group's input port: the member's it stands for
    if (g && !p) return null;
    const [member, input] = p ? p.port : [id, port];
    return {into: dropTarget(member, input, replace)};
  }
  // the instance whose box (not a Group's, an In's or an Out's) element t is in, as [id, null], or null
  function boxUnder(t) {
    const n = t && t.closest && t.closest(".node");
    if (!n || n.classList.contains("group-box") || n.dataset.id === IN || n.dataset.id === OUT) return null;
    return [n.dataset.id, null];
  }
  // what a drop onto instance id's input `port` (null: onto its box) wires, [id, port] or null: onto a
  // Router, its lowest free input unless `replace` (routerTarget); `moving`: the input whose wire
  // is being dragged off, free for it
  function dropTarget(id, port, replace, moving) {
    const b = (graph.instances || []).find(i => i.id === id);
    if (!b) return port ? [id, port] : null;
    const wires = moving ? graph.wires.filter(w => w.to[0] !== moving[0] || w.to[1] !== moving[1]) : graph.wires;
    const to = routerTarget(b, wires, port, replace);
    return to ? [id, to] : null;
  }
  function build() {
    shown = scene();
    showCrumb();
    places = Object.fromEntries(shown.boxes.map(b => [b.id, {x: b.place[0], y: b.place[1]}]));   // node_graph.places
    ports = {}; thumbs = {};
    boxesG.textContent = "";
    for (const b of shown.boxes) drawBox(b);
    drawWires();
    boundsChanged();
    if (grouping) {                         // the Group just made: selected
      const g = (graph.groups || []).find(g => grouping.every(id => g.members.includes(id)));
      if (g) { selected = new Set([g.id]); grouping = null; }
    }
    if (pending) { selected = new Set(pending.filter(id => places[id])); if (pending.length === 1) added = pending[0]; pending = null; }   // a paste's; one box: chosen below
    selected = new Set([...selected].filter(id => places[id]));
    if (wire && ![...graph.wires, ...shown.wires.map(w => w.real)].some(w => w.to.join("/") === wire)) wire = null;
    select(selected.size ? {boxes: [...selected]} : wire ? {wire} : null);
    if (added && places[added]) { const id = added; added = null; choose(id); }
    else if (added && graph.instances.some(b => b.id === added)) added = null;    // not in this view
  }
  function select(what) {                   // {box}, {boxes: [ids]}, {wire} or null
    selected = new Set(what && (what.boxes || (what.box ? [what.box] : [])));
    wire = what && what.wire || null;
    boxesG.querySelectorAll(".node").forEach(g => g.classList.toggle("selected", selected.has(g.dataset.id)));
    wiresG.querySelectorAll(".wire").forEach(p => p.classList.toggle("selected", wire === p.dataset.to));
    removeBtn.disabled = !(selected.size || wire);
  }
  function chooseNone() { select(null); dropSelection(); }      // no box selected, here or in Parameters
  const selectBoxes = ids => select(ids.length ? {boxes: ids} : null);
  // Several boxes selected at once: Parameters keeps the one it shows. One left alone is shown there, none lets go
  const chooseBoxes = ids => ids.length === 1 ? choose(ids[0]) : ids.length ? selectBoxes(ids) : chooseNone();
  function chooseAdded(id) {                // a box just added: chosen now if drawn, else when it is (build)
    added = null;
    if (places[id]) choose(id); else added = id;
  }
  function choose(id) {                     // a clicked box: the last Preview, its parameters brought into view
    select({box: id});
    clicked = id;
    selectBox({instance: id});
  }
  function removeSelected() {               // the selected boxes, or the wire: one edit
    if (selected.size) edit([...selected].flatMap(id => (groupById(id) ? groupById(id).members : [id]))
                                .map(id => ({op: "remove_instance", id})));
    else if (wire) {
      const w = shown.wires.find(w => w.real.to.join("/") === wire), to = wire.split("/");
      edit(w && w.held ? [letGo(w.held)] : [{op: "remove_wire", to}, ...keptIn(to)]);
    }
    else return;
    select(null);
  }
  const letGo = held => ({op: "remove_group_input", id: held.group, from: held.from});
  // Inside an opened Group, taking away an In point's last wire (the one into `to`, with no new wire
  // `into` a member) keeps the point: the edit that holds its source.
  function keptIn(to, into) {
    const g = opened && groupById(opened);
    const w = g && graph.wires.find(w => w.to.join("/") === to.join("/"));
    if (!w || into || g.members.includes(w.from[0]) || !g.members.includes(w.to[0])) return [];
    const other = graph.wires.some(x => x !== w && x.from.join("/") === w.from.join("/") && g.members.includes(x.to[0]));
    return other ? [] : [{op: "group_input", id: g.id, from: w.from}];
  }
  function bypassSelected() {               // B: the selected boxes' Bypass, all on, or all off if all are on
    const byId = Object.fromEntries((state.instances || []).map(i => [i.id, i]));
    const ids = [...selected].filter(id => byId[id] && byId[id].params.some(p => p.id === CFG.bypass));
    if (!ids.length) return say("None of the selected boxes has a Bypass");
    const on = !ids.every(id => byId[id].bypassed);
    for (const id of ids) send(paramAddress(id, CFG.bypass), on ? 1 : 0);
  }
  function say(text) { msg.textContent = text; }
  async function copySelected() {
    if (!selected.size) return say("Select boxes to copy");
    const r = await api("/api/graph/copy", {ids: [...selected]});
    if (!r.ok) return say(r.error || "Can't copy those boxes");
    if (await writeClipboard(r.text)) say(`Copied ${selected.size} box${selected.size > 1 ? "es" : ""}`);
    else say("Can't reach the clipboard");
  }
  async function writeClipboard(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (err) { /* below */ }
    const t = el("textarea", {value: text});           // older webviews: copy from a hidden text box
    Object.assign(t.style, {position: "fixed", left: "-9999px"});
    document.body.append(t); t.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
    t.remove(); view.focus({preventScroll: true});
    return ok;
  }
  function pasteAt() {                      // the pointer, else the middle of the view
    if (pointer) return [Math.round(pointer.x), Math.round(pointer.y)];
    return [Math.round((view.clientWidth / 2 - cam.tx) / cam.k), Math.round((view.clientHeight / 2 - cam.ty) / cam.k)];
  }
  async function pasted(r) {
    if (!r.ok) return say(r.error || "Can't paste that");
    say("");
    pending = r.ids;
    if (pending.every(id => places[id])) { chooseBoxes(pending); pending = null; }   // the graph came first
  }
  async function pasteText(text, inputs) {
    if (!text || !text.trim()) return say("The clipboard has no boxes to paste: copy boxes in the node graph first");
    pasted(await api("/api/graph/paste", {text, at: pasteAt(), inputs: !!inputs, ...(opened ? {group: opened} : {})}));
  }
  async function pasteClipboard(inputs) {   // Edit > Paste: the clipboard read by the page
    let text = "";
    try { text = await navigator.clipboard.readText(); }
    catch (err) { return say("Can't read the clipboard here: click the node graph and press Ctrl+V"); }
    pasteText(text, inputs);
  }
  async function duplicateSelected() {
    if (!selected.size) return say("Select boxes to duplicate");
    pasted(await api("/api/graph/duplicate", {ids: [...selected], ...(opened ? {group: opened} : {})}));   // inside an opened Group: its members
  }
  function moveBox(e, b, g) {               // a selected box moves the selection with it
    const start = point(e), ids = selected.has(b.id) && selected.size > 1 ? [...selected] : [b.id];
    const from = Object.fromEntries(ids.map(id => [id, {...places[id]}]));
    const gs = Object.fromEntries(ids.map(id => [id, boxesG.querySelector(`.node[data-id="${CSS.escape(id)}"]`)]));
    let moved = false;
    busy = true;
    const move = m => {
      const p = point(m), dx = p.x - start.x, dy = p.y - start.y;
      if (!moved && Math.hypot(dx, dy) < 3) return;
      moved = true;
      for (const id of ids) {
        places[id] = {x: from[id].x + dx, y: from[id].y + dy};     // anywhere: the canvas pans every way
        if (gs[id]) gs[id].setAttribute("transform", `translate(${places[id].x},${places[id].y})`);
      }
      drawWires(); boundsChanged();
    };
    const up = () => {
      removeEventListener("mousemove", move); removeEventListener("mouseup", up);
      busy = false;
      if (!moved) return;
      g.dataset.moved = "1";
      edit(ids.map(id => ({op: "place", id, position: [Math.round(places[id].x), Math.round(places[id].y)]})));
    };
    addEventListener("mousemove", move); addEventListener("mouseup", up);
  }
  const dotOf = k => boxesG.querySelector(`.port[data-key="${CSS.escape(k)}"]`);
  function dragWire(k, dir, e) {            // from an output: wire it; from a wired input: rewire or unwire
    const [id, port] = k.split("/");
    let source = dir === "out" ? real(id, port, "out") : null, drawn = [id, port], target = null, held = null;
    if (dir === "in") {
      const w = shown.wires.find(w => w.to[0] === id && w.to[1] === port);
      if (!w) return;
      source = w.real.from; drawn = w.from; target = w.real.to; held = w.held;
    }
    if (!source) return;
    const s = ports[key(drawn[0], drawn[1], "out")];
    const a = at(key(drawn[0], drawn[1], "out"));
    const line = node("path", {class: "wire", stroke: colour(s && s.kind), "stroke-dasharray": "3 3"});
    wiresG.append(line);
    busy = true;
    // what a drop would wire (#434): any drawn input but the In and Out boxes', the nearest within
    // SNAP screen px of the pointer; it is highlighted, and the wire drawn to it
    const rowOf = (box, p) => (shown.boxes.find(b => b.id === box) || {inputs: []}).inputs.find(q => q.id === p);
    const heldAt = q => q.endsWith("/in") && !!(rowOf(...q.split("/", 2)) || {}).from;       // a held row
    const inputs = Object.keys(ports).filter(q => q.endsWith("/in") && real(...q.split("/", 2), "in") || heldAt(q)).map(spot);
    let snap = null;
    const pick = m => {
      const p = point(m), q = nearestPort(inputs, p, SNAP / cam.k);
      if ((q && q.key) !== (snap && snap.key)) {
        if (snap) dotOf(snap.key).classList.remove("snap");
        if (q) dotOf(q.key).classList.add("snap");
        snap = q;
      }
      return q || p;
    };
    let moved = false;
    const move = m => {
      moved = moved || Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) >= 3;
      line.setAttribute("d", curve(a, pick(m)));
    };
    const up = m => {
      removeEventListener("mousemove", move); removeEventListener("mouseup", up);
      pick(m);
      line.remove();
      if (snap) dotOf(snap.key).classList.remove("snap");
      busy = false;
      const over = m.target && m.target.dataset && m.target.dataset.dir === "in" ? m.target.dataset.key : null;
      const over_ = (snap ? snap.key : over || "").split("/");
      // a Group port: its member's; else a box moved onto, not the wire's own source's: a Router takes it (#717)
      const offBox = moved && m.target && m.target.closest && !m.target.classList.contains("port-hit");
      const body = offBox ? boxUnder(m.target) : null;
      // onto a Group's box, a wired input of it or a held row: its source is held on it, and what is wired
      // stays, as a Router's does (#717); Shift replaces the input dropped on
      const n = over_.length > 2 ? null : offBox && m.target.closest(".node.group-box");
      const g = moved ? groupById(over_.length > 2 ? over_[0] : n && n.dataset.id) : null;
      const row = g && over_.length > 2 ? rowOf(g.id, over_[1]) : null;
      const back = dir === "in" && over_[0] === id && over_[1] === port;   // let go where it was picked up
      const taken = row && (row.from || graph.wires.some(w => w.to.join("/") === row.port.join("/")));
      const hold = !!g && !back && !g.members.includes(source[0]) && (!row || (taken && (!!row.from || !m.shiftKey)));
      const onto = hold ? null : over_.length > 2 ? real(over_[0], over_[1], "in") : body && body[0] !== source[0] ? body : null;
      const into = onto && dropTarget(onto[0], onto[1], m.shiftKey, target);     // onto a Router: a new input (#717)
      const same = back || (into && target && into[0] === target[0] && into[1] === target[1]);
      if (!moved && dir === "in") return select({wire: target.join("/")});     // a click: its wire, as on the wire
      const off = hold && row && row.from && m.shiftKey ? row.from : null;      // Shift onto a held row: replaced
      if (hold && held && held.group === g.id && !off) return;                  // a held row back on its own box
      const edits = [];
      if (dir === "in" && !same) edits.push(held ? letGo(held) : {op: "remove_wire", to: target});
      if (hold) {
        if (off) edits.push(letGo({group: g.id, from: off}));
        edits.push({op: "group_input", id: g.id, from: source});
      }
      if (into && !same) edits.push({op: "add_wire", from: source, to: into});
      if (dir === "in" && !same && !held && !hold) edits.push(...keptIn(target, into));
      if (edits.length) edit(edits);
    };
    addEventListener("mousemove", move); addEventListener("mouseup", up);
  }
  function update(s) {
    if (!root) make();
    state = s;
    if (!s.graph) return;
    graph = s.graph;
    const g = opened && groupById(opened);              // the names too: a Matrix output's label isn't in the graph
    const named = g ? pointsIn(g).map(p => p.name) : (graph.groups || []).flatMap(x => heldRows(x).map(p => p.name));
    const now = JSON.stringify([graph.instances, graph.wires, graph.groups, opened, named]);
    if (now !== sig && !busy) {
      sig = now; build();
      if (fitNext) { fitNext = false; fitAll(); }
      else fitIfLost();                     // another patch, an undo: what it shows, in view
    }
    removeBtn.disabled = !(selected.size || wire);
    [hint.textContent, hint.title] = graphHint(mouseNav);
    if (s.thumbs_paused) { hint.textContent += " · Thumbnails paused: an Output is on air"; hint.title += ". Thumbnails don't update while an Output is on air (File > Settings > Thumbnails)"; }
    showLock(s.edit_lock);
    if (s.edit_refused) { hint.textContent += " · Edits locked: not enough graphics memory while on air"; hint.title += ". " + s.edit_refused; }
    fitBtn.title = `Every box in view (F); middle-drag or ${mouseNav.pan === "middle_right" ? "right-drag" : "Alt+drag"} pans, `
      + `the wheel ${mouseNav.wheel === "pan" ? "pans" : "zooms"}, a drag on the background ${mouseNav.background_drag === "pan" ? "pans" : "selects"}`;
    const byId = Object.fromEntries(s.instances.map(i => [i.id, i]));
    for (const g of boxesG.children) {
      const id = g.dataset.thumb, inst = byId[id];     // a Group's: its first output's instance
      if (!inst) continue;
      g.classList.toggle("idle", !!inst.idle);
      g.classList.toggle("bypassed", !!inst.bypassed && g.dataset.id === id);   // its Bypass is on (not a Group's)
      showTallyClass(g, inst);
      g.classList.toggle("armed", !!(inst.pending && inst.pending.length));
      const members = g.dataset.id !== id && groupById(g.dataset.id) ? groupById(g.dataset.id).members : [];
      g.classList.toggle("error", wrong(inst) || members.some(m => wrong(byId[m])));   // a Group: any member's
      g.classList.toggle("last-preview", g.dataset.id === s.last_preview);
      if (inst.thumb_frame >= 0 && thumbs[id] !== inst.thumb_frame) {     // static: fetched only when it changes
        thumbs[id] = inst.thumb_frame;
        g.querySelector("image").setAttribute("href", `/api/preview/${encodeURIComponent(id)}.png?f=${inst.thumb_frame}`);
      }
    }
  }
  // what the self-test reads: the boxes and wires drawn against the patch, and the box it clicked
  window.graphReport = () => !graph ? null : {
    // what is drawn against the patch the state says it has: every instance, but at the top level
    // a Group's members as its one box, and in an opened Group its members with In and Out
    boxes: boxesG.querySelectorAll(".node").length, instances: expectedBoxes(),
    wires: wiresG.querySelectorAll("path.wire").length, expected_wires: shown.wires.length,
    dashed: wiresG.querySelectorAll("path.wire.feedback[stroke-dasharray]").length,
    expected_dashed: shown.wires.filter(w => w.feedback).length,
    coloured: [...wiresG.querySelectorAll("path.wire")].every(p => p.getAttribute("stroke") === colour(p.dataset.kind))
      && [...boxesG.querySelectorAll(".port:not(.field)")].every(c => c.getAttribute("fill") === colour(ports[c.dataset.key].kind))
      && shown.boxes.filter(b => b.module !== "Group" && b.id !== IN && b.id !== OUT).every(b => {
        const g = boxesG.querySelector(`.node[data-id="${CSS.escape(b.id)}"]`);   // each box outlined in
        return !!g && g.style.getPropertyValue("--category") === ((graph.categories || {})[b.category] || "");
      }),                                   // its module's category's colour
    clicked, last_preview: state.last_preview, opened, groups: (graph.groups || []).length};
  function expectedBoxes() {
    const groups = graph.groups || [], g = opened && groupById(opened);
    if (g) return state.instances.filter(i => g.members.includes(i.id)).length + 2;
    const inside = new Set(groups.flatMap(x => x.members));
    return state.instances.filter(i => !inside.has(i.id)).length + groups.length;
  }
  window.graphRemoveSelected = () => removeSelected();
  window.graphRename = () => { if (selected.size === 1) rename([...selected][0]); };
  window.graphCopy = () => copySelected();
  window.graphPaste = inputs => pasteClipboard(inputs);
  window.graphDuplicate = () => duplicateSelected();
  window.graphSelect = ids => selectBoxes(ids);       // for checking it by hand: the boxes selected
  window.graphSelected = () => [...selected];
  window.graphFit = () => fitAll();
  window.graphTidy = () => tidy();
  window.graphUndo = () => undo();
  window.graphGroup = () => groupSelected();
  window.graphUngroup = () => ungroupSelected();
  window.graphPlaceGroup = name => placeGroup(name, pasteAt(), {});     // the Group library pane's Add
  let lastAdd = null;                       // where the Shader manager's Add last put one, and how many there
  window.graphAddModule = module => {        // the Shader manager's Add: the view's middle (or the pointer, still
    if (!graph) return Promise.resolve({ok: false, error: "No patch is running"});    // over the graph), each
    const [x, y] = pasteAt();                // Add in a row a step down and right of the last, not on top of it
    lastAdd = lastAdd && lastAdd.x === x && lastAdd.y === y ? {x, y, n: lastAdd.n + 1} : {x, y, n: 0};
    return addModule(module, {x: x + lastAdd.n * 30, y: y + lastAdd.n * 30}, null);
  };
  window.graphPlaceModule = async module => {   // Paste Shadertoy shader's Add and place: onto the selected
    const middle = [Math.round((view.clientWidth / 2 - cam.tx) / cam.k), Math.round((view.clientHeight / 2 - cam.ty) / cam.k)];
    const instance = {module, position: middle}, inside = opened ? {group: opened} : {};
    if (wire) {                               // wire, else (one with no input can't go on a wire) the middle of the view
      const r = await api("/api/edit", {edits: [{op: "insert_instance", instance, on: wire.split("/"), ...inside}]});
      if (r.ok) return r;
    }
    return edit([{op: "add_instance", instance, ...inside}]);
  };
  window.graphSaveGroup = id => saveGroup(id || [...selected].find(groupById));
  window.graphSelectNone = () => select(null);
  window.graphOpen = id => openGroup(id || null);   // a Group's id; null: back to the top level
  // Edit > Find in node graph: the pane shown first if it's hidden or behind another tab (in its own
  // window, if that is where it was: that window's Ctrl+F finds there), then its find box focused
  const graphShown = () => !!root && !$("parked").contains(root) && root.getClientRects().length > 0;
  window.graphFind = async () => {
    if (!root) return;
    if (!graphShown()) {
      await api("/api/layout", {op: "show", pane: "graph"});
      for (let i = 0; i < 30 && !graphShown(); i++) await new Promise(r => setTimeout(r, 100));
    }
    if (graphShown()) { findInput.focus(); findInput.select(); }
  };
  window.graphFound = text => { findInput.value = text; showFound(); return findHits; };     // the find box typed into
  window.graphPickFound = i => { if (findHits[i]) pickFound(findHits[i]); };              // and a match picked
  window.graphRedo = () => redo();
  window.graphExercise = () => {            // click the first box with an output, as a performer would
    const b = graph && shown.boxes.find(b => b.outputs.length && !b.members && b.id !== IN && b.id !== OUT);
    const g = b && boxesG.querySelector(`.node[data-id="${CSS.escape(b.id)}"]`);
    if (g) g.dispatchEvent(new MouseEvent("click", {bubbles: true}));
    return b ? b.id : null;
  };
  return {update};
})();
