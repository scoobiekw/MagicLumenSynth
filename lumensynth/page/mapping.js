// ---------------------------------------------------------------- the Outputs window (#66, #974)
// Every output on the canvas and one output's corners, in one place, on one stage (its pan, zoom, Fit,
// scrollbars and Snap are the same in both). It opens on All outputs: every Viewport Out's viewport over
// the picture (canvas.js: canvasView, and canvasEdit for the drags). A double-click on one opens it: its
// Output, Input, Both or Camera view, where its surfaces (mapping.py) are fitted; "All outputs" and Esc
// step back out. Either way one output is the picked one (mappingList): the one last selected in a node
// graph or picked here, else the one it showed, else the patch's first. Under the top bar it says where
// you are (MagicLumenSynth#956): which screen, whether a drag shows there now, what the view means,
// which picture, and what a drag or the arrows move (the other surfaces dimmed).
// The layout (#964; docs/research/mapping-ui-fullscreen.svg): a top bar; at the left the Output list
// (projectors.js, #967) and, with an output open, its surfaces and masks; the stage; at the right the
// picked output's own switches and its current surface's viewport and, with it open, the settings of the
// surface or mask picked in sections that fold, or with none picked (a press on the empty stage,
// "Whole output") the output's keystone, blend helper and mapping file; hints at the bottom. What only
// one of the two shows has the class all-only or one-only. View > Outputs or "Fill window" lends the
// pane out of its tile (tiles.lend) to fill the window, with nothing else in sight but a Blackout's badge
// and, while a menu is open (Alt, F10), the menu bar. In a narrow tile an open output's side columns fold
// away; All outputs has the settings above the stage and the list below it.
// "Both" puts the input above the output, each a stage with its own view and selection: the one
// pressed, wheeled over or focused is worked on, and the rest of the pane is about that one.
// Output view: the Mapping's output (its wire's picture, cut to its own size) with each surface's
// corner pin. Input view: the picture wired into the current surface's input, with the input
// region of each surface that shows it. Drag a corner, or a surface's inside to move all four;
// Shift-click adds to the selection (the add modifier Mouse navigation's Selection modifiers say,
// #455: mappingPick); drag the background to select in a box. Arrows nudge the
// Soft edges (#70) are shaded in both views: in the input region's own space, so in the Output
// view through the corner pin, flips and turn as the shader takes them. The blend helper sets the
// checked Mappings' input regions and soft edges for a row or grid (map_blend).
// selection by CFG.mapping.nudge px of the view's frame (Shift: more, Alt: less), Tab steps
// through the corners, Ctrl+Z / Ctrl+Y undo and redo (the host keeps each Mapping's undo),
// Delete removes the current surface. E and T (or the Edit and Test card buttons) flip the
// Mapping's edit and test_card parameters, which draw the outlines and the test card into its
// output (#68); the pane tells the host its current surface and the points selected on the
// Output view, or the keystone corner picked (map_select), which edit mode highlights, with a
// crosshair on each point so the wall shows which point a nudge moves (#317). A drag is one
// gesture (map_gesture start ... end) around
// map_points edits sent one at a time, each the latest position (so no faster than the host takes
// them): one undo step. Nudge, rotate and scale are map_transform edits: the host does the maths,
// a positive angle turning clockwise. Between drags the pane follows the host's state, so changes
// over OSC or from another window show. The side panel's .map-extras is where the mesh, soft
// edges and masks (#69-#71) go.
// Mesh (#69; mesh.py): a surface's mesh shows on the Output view as lines through its points,
// with a handle on each inner point of the current surface (its corners are the pin's). Its
// points select, drag and nudge as corners do (map_points "mesh", map_transform [sid, row, col]);
// R / C select the row / column of the point last picked. Alt+click or a double-click on the
// current surface's mesh adds a row or column there (#961; addLine: the one that crosses the nearest of
// its lines; the host finds the place in the picture), and Delete removes the whole one picked
// (removeLine). Tab steps through its points too, and Ctrl or Cmd+arrows pick the point beside
// (pickBeside). A picked point stays the one picked as rows come and go (followMesh). Weld joins the selected corners
// of different surfaces so they move together (map_weld), Unweld parts them.
// Snap and the drag's keys (#960): with Snap on, a dragged corner lands on another surface's
// corner within SNAP_PX, or on the frame's edges and centre (mapSnap; map_points "snap"), the
// whole selection moving as far, and guide lines show what it took. Pressed once a drag is under
// way, Shift keeps it to one axis and Ctrl or Cmd stops the snapping; held at the press they are
// the selection modifiers.
// The surface list and its keys (#959): a double-click on a name renames it in place (Enter keeps it;
// Esc or a click elsewhere drops it), Ctrl or Cmd+D duplicates the current surface and Reset corners
// puts it back over the whole output. Duplicate and Undo work with the focus anywhere in the pane;
// the other keys only on the stage, as before.
// Each row of the surface list has an eye (the surface's `visible`: off the wall), a handles switch
// (its outline and handles left out of this pane alone; view state) and a padlock (its `locked`,
// kept in the patch). The pane's edits are sent as a hand's ("hand": true), so the host refuses
// what would change a locked surface, or anything of a locked Mapping (mapping.py); here a locked
// surface also has no handles and leaves the selection.
// Masks (#71) are in the Output view only: Draw mask, then click points and close it with Enter or
// by clicking the first (Esc cancels, Backspace drops the last). Their points drag, select and
// nudge as corners do; a rounded point's bezier handles show on the current mask and drag too.
// The Masks list turns each on and off, picks one, reorders them (drag, ↑ ↓); its fields set the
// name, feather (output px), invert, and round or sharp points.
// What a press on the Mapping stage does to its selection `sel` (#455): [the selection, the drag's
// kind]. `ks`: the point's key ([k]), or a surface's or mask's (whole), or null (the background,
// where a box drag starts). `mode` is selectMode's: "add" (Shift, or as Mouse navigation's
// Selection modifiers say) adds or, on a selected point, takes out; "remove" takes out; null picks.
function mappingPick(mode, sel, ks, whole = false) {
  const now = new Set(sel);
  if (!ks) return [mode === "add" ? now : new Set(), "box"];
  if (mode === "remove" || (mode === "add" && !whole && now.has(ks[0]))) {
    ks.forEach(k => now.delete(k));
    return [now, "none"];
  }
  if (mode === "add") { ks.forEach(k => now.add(k)); return [now, "points"]; }
  return [ks.every(k => now.has(k)) ? now : new Set(ks), "points"];
}
// The stage's view (scoobiekw/MagicLumenSynth#955): where the frame (the canvas's or an input picture,
// the output, or the camera's) is drawn, moved over as the node graph's boxes are. A view is {s, x, y}: the
// frame's top-left corner at (x, y) stage px, s stage px to each of its own. A box is
// [x0, y0, x1, y1] in frame fractions. "Today's view" is the frame as large as the stage allows.
const MAP_VIEW = {pad: 16, zoom: [0.25, 8], floor: 0.02, bar: 10, thumb: 24, margin: 40};
// today's scale: a w x h frame just fitting an sw x sh stage, `pad` round it
function mapScale(w, h, sw, sh) {
  return Math.min(Math.max(sw - 2 * MAP_VIEW.pad, 10) / w, Math.max(sh - 2 * MAP_VIEW.pad, 10) / h);
}
// Fit: `box` (the frame and every handle) whole in the stage, centred, never closer than today's view
function mapFit(w, h, sw, sh, [x0, y0, x1, y1]) {
  const s = Math.min(mapScale(w, h, sw, sh), mapScale(w * (x1 - x0), h * (y1 - y0), sw, sh));
  return {s, x: sw / 2 - (x0 + x1) / 2 * w * s, y: sh / 2 - (y0 + y1) / 2 * h * s};
}
// view v zoomed by `factor` about stage point (px, py): what is under it stays there. From a quarter
// of today's scale (`base`), or as far out as Fit needs (`fitted`), to 8 times it; a view already past
// either (the stage was resized) stays there till it is zoomed back
function mapZoom(v, [px, py], factor, base, fitted) {
  const lo = Math.max(MAP_VIEW.floor * base, Math.min(MAP_VIEW.zoom[0] * base, fitted)), hi = MAP_VIEW.zoom[1] * base;
  const s = Math.min(Math.max(hi, lo, v.s), Math.max(Math.min(lo, v.s), v.s * factor));
  return {s, x: px - (px - v.x) * s / v.s, y: py - (py - v.y) * s / v.s};
}
// one scrollbar along an axis of the stage (v long), the frame and handles spanning lo..hi: null
// when all show, or there is no room for a bar (graph.js's reach, #635)
function mapReach(lo, hi, v) {
  const track = v - MAP_VIEW.bar;
  if ((lo >= 0 && hi <= v) || track < MAP_VIEW.thumb) return null;
  const a = Math.min(0, lo - MAP_VIEW.margin), b = Math.max(v, hi + MAP_VIEW.margin), span = b - a;
  if (span <= v + 0.5) return null;
  const thumb = Math.min(track, Math.max(MAP_VIEW.thumb, track * v / span));
  return {a, b, span, track, thumb, at: (track - thumb) * -a / (span - v)};
}
// whether any of the fw x fh frame at (x, y), or a handle (frame fractions), shows in an sw x sh stage
function mapSees({x, y}, fw, fh, sw, sh, points) {
  return (x < sw && x + fw > 0 && y < sh && y + fh > 0)
    || points.some(([u, v]) => x + u * fw > 0 && x + u * fw < sw && y + v * fh > 0 && y + v * fh < sh);
}
// The frame and `points` (its handles), as a box: what Fit takes in. A point thrown far off (a region, a
// mesh through a nearly folded pin) counts no further than 10 frames out, so the frame never shrinks to
// nothing
function mapBox(points) {
  const box = [0, 0, 1, 1];
  for (const p of points) {
    for (let i = 0; i < 2; i++) {
      const v = Math.min(Math.max(p[i] || 0, -10), 11);
      box[i] = Math.min(box[i], v); box[i + 2] = Math.max(box[i + 2], v);
    }
  }
  return box;
}
// whether Snap is on: the button, for every view
function mapSnaps() { return localStorage.getItem("lumensynth.mapping.snap") !== "off"; }
// Where dragged corners land with Snap on (#960), as mapping.py's snap() has the host do it: the one
// nearest one of `targets` within radii [rx, ry] (frame fractions) lands on it, else across and down
// each take the nearest of `lines` (the frame's edges and centre; or [across's, down's], with other
// viewports' edges among them, #972); the others move as far. `axis` ("x"
// or "y"): the drag is held to it, so only that one moves. {points: the corners' places, dx, dy: how
// far the snap moved them, x, y: where it took them across and down (or null), corner: the corner it
// took (or null), axis}
function mapSnap(moved, targets, [rx, ry], lines, axis = null) {
  const out = {points: moved.map(p => p.slice()), dx: 0, dy: 0, x: null, y: null, corner: null, axis};
  let best = null;
  moved.forEach(([x, y], i) => {
    for (const [tx, ty] of targets) {
      const d = ((tx - x) / rx) ** 2 + ((ty - y) / ry) ** 2;
      if (d <= 1 && (!best || d < best.d)) best = {d, i, at: [tx, ty]};
    }
  });
  if (best) out.corner = best.at;
  [["x", "dx", rx], ["y", "dy", ry]].forEach(([name, by, r], a) => {
    if (axis && axis !== name) return;
    let hit = best && {i: best.i, where: best.at[a]};
    if (!hit) moved.forEach((p, i) => {
      for (const line of Array.isArray(lines[0]) ? lines[a] : lines) {
        const far = Math.abs(line - p[a]);
        if (far <= r && (!hit || far < hit.far)) hit = {i, where: line, far};
      }
    });
    if (!hit) return;
    out[by] = hit.where - moved[hit.i][a];
    out[name] = hit.where;
    out.points.forEach((p, i) => { p[a] = i === hit.i ? hit.where : p[a] + out[by]; });
  });
  return out;
}
const mappingPane = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const svgEl = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  const key = (sid, n) => `${sid}/${n}`;
  const mkey = (sid, r, c) => `${sid}/${r},${c}`;     // a mesh point's
  const parse = k => {                      // [sid, corner n] or [sid, [row, col]]
    const i = k.lastIndexOf("/"), rest = k.slice(i + 1);
    return [k.slice(0, i), rest.includes(",") ? rest.split(",").map(Number) : Number(rest)];
  };
  const SNAP_PX = 10;                       // on screen: how near a dragged corner or side snaps
  const HANDLE_PX = 8;                      // ... and how near a viewport's edge or corner a press takes it
  const MESH_HANDLES_MOST = 33 * 33;        // a denser mesh shows its lines, without handles
  let box = null, picker, where, swatchEl, sizeEl, viewBtns, stage, frame, clip, img, none, svg, list, fields, msg, files, fileName;
  let full = false, fullBtn;                // filling the window (#964)
  // Both (#964): the input's stage above the output's. The stage worked on is in the variables above
  // (view, stage, ..., sel); the other one waits in `other`, swapped in to be drawn (swapStages)
  let other = null, mainStage, mainWrap, second = null, bothBtn;
  let picked = true;                        // the right column is the surface's or mask's; false: the projector's
  let snapBtn, screenLine, sideTitle, sideOther, sects, surfaceBox, maskBox, projBox;
  let blendBox, blendIds = null, blendSig = "", blendFields;  // the blend helper: its Mappings (checked ids)
  let blendPlan = null, blendAsked = "", blendTimer = 0, blendView, blendSays;  // its plan (#303), preview
  let mid = null, view = "all", local = null, info = null, current = null, state = null;
  let heard;                                // the surface the host last said is picked (map_select), for this Mapping
  let sel = new Set();                      // the selected points ("surface id/n") of this view
  // All outputs (#974): the scene drawn (canvasScene), and a viewport's drag, here or on the Input view:
  // {mapping, surface, x0, y0, x, y, moved, count (2: a double-click's second press), guides, and dragKeys'}
  let scene = null, takesSig = "", vdrag = null, outTitle, outSize;
  let drag = null;                          // {kind: "points" | "box", from: {key: [x, y]}, x0, y0, x, y, moved, kept,
                                            //  guides (mapSnap's), and dragStart()'s keys}
  let inflight = false, pending = null, gesture = null;     // gesture: the Mapping a drag's gesture is open on
  let landedAt = 0;                         // when the last edit's answer came: a poll asked for before it may not have it
  let steps = [];                           // undos and redos waiting for the drag just let go to land (undoRedo)
  let shown = {src: null, frame: -1}, listSig = "", dragged = null;     // shown: the Camera view's picture in img
  let live;                                 // the stage's live picture (#952); live.drawn: the key of what is on it
  let before = null;                        // the surface ids before an Add or Duplicate: the new one becomes current
  const hiddenHandles = new Set();          // "mapping/surface" left out of this pane: the handles switch
  let patchSeen = null;                     // the state's patches_opened: another patch's ids hide nothing
  let lockNote, listKeys, maskKeysRow;      // the locked Mapping's note; the lists' buttons
  let fw = 1, fh = 1;                       // the frame on screen, px
  // this window's views, one for each picture shown (pictureKey): {box} follows the stage, fitting
  // it (Fit), until a pan or zoom makes it {s, x, y}; placed: the one on screen; panning: a pan drag
  let views = {}, placed = null, panning = null, zooming = null, bars = null, fitBtn;
  let override = {};                        // mesh points mid-drag: {mkey: [x, y] on the output}
  let lastMesh = null;                      // the mesh point (or corner) R / C go from
  let presses = [];                         // the last two presses on the stage: {sid (the surface under it), was
                                            //  (the one worked on before it), x, y, alt, mod, moved, count} or null
  let adding = null;                        // a row or column asked for: {mid, sid, line, at (where they stood), other}
  let snapOn = mapSnaps();
  let curMask = null, focus = "surface";    // the current mask; which the side panel and Delete act on
  let drawing = null;                       // a mask being drawn: {points: [[x, y]], hover: [x, y] | null}
  let beforeMasks = null, maskList, maskFields, maskSig = "", draggedMask = null;
  let toggles = {}, told = null;            // the Edit and Test card buttons; the selection last sent
  let telling = 0, toldAt = 0;              // how many of those aren't answered yet; when the last answer came
  let pointFields;                          // the one selected point's place, in px: typed in
  let viewport;                             // the current surface's viewport: numbers and 1:1 (#972)
  let keyOn = false, kframe = null, kSel = null, keyBtns;  // the keystone (#305): shown, its frame, the corner picked
  let checkSel;                             // the Blend check menu (#304)
  let fitCheck, keptNote, listButtonRow, maskPart, straightRows;    // Fit to a surface (#973)
  let blendFits = {};                       // Mapping id -> its Fit to a surface, as the blend list last had it
  let flipped = {};                         // "mapping/pid" -> the value last sent (E, T, an eye), until the state has it
  // the Camera view (#343): the Mapping's kept camera-mapping scan, a surface's corners dragged on it
  let camBar, camSel, ptzSel, lightSel, meshSel, scanBtn, camSays;
  let scanInfo = null, scanAsked = null, scanPoll = 0, scanRun = null;  // the kept scan's info; the running scan's status
  let camQuad = null, camFor = "", camDrag = null;  // the corners on the camera picture (0..1), whose; a drag
  let camWrap, projList, setBtn, resumeBtn, covBtn, legend, targetIn, allBtn, togetherBox;   // several projectors (#363, #364, #366)
  let blendSel, blendBtn, clearBlendBtn;    // blend maps (#365)
  let covQuad = null, covFor = "";          // the target's corners on the coverage picture (0..1), whose
  let projOn = new Set(), covOn = false, covInfo = null, covAsked = null, covStamp = 0;

  const dragging = () => !!(drag || camDrag || vdrag);
  async function edit(edits) {
    const r = await outputsEdit(edits.map(e => {
      const skip = e.snap ? hiddenIn(e.id) : [];              // no snapping to a corner the pane hides
      return {...e, hand: true, ...(skip.length ? {snap_skip: skip} : {})};
    }));
    landedAt = performance.now();
    msg.textContent = r.ok ? "" : r.error || "That edit can't apply";
    return r;
  }
  // Fit to a surface (#973): off, the first surface alone is drawn, straight over the whole output, so the
  // pane offers none of what fits a picture to a surface, and on the Output view nothing to work on
  const fitted = () => !!local && local.fit !== false;
  const flat = () => view === "to" && !fitted();
  const surfaces = () => (!local ? [] : fitted() ? local.surfaces : local.surfaces.slice(0, 1));
  const surface = sid => surfaces().find(x => x.id === sid);
  const size = () => (view === "all" ? state.canvas : view === "to" ? info.size : view === "camera" ? (scanInfo ? scanInfo.camera_size : [16, 9]) : info.input_size);
  const masks = () => (fitted() && local.masks ? local.masks : []);
  const mask = id => masks().find(x => x.id === id);
  const pointsOf = id => {                  // a surface's points in this view, or a mask's (Output only)
    const s = surface(id);
    if (s) return s[view];
    const m = view === "to" ? mask(id) : null;
    return m ? m.points : null;
  };
  const maskKeys = m => m.points.map((_, i) => key(m.id, i + 1));
  const mapLocked = () => !!(info && info.locked);            // the Mapping's own lock: every surface and mask
  const keyLocked = () => !!(info && info.keystone_locked);   // the keystone's own, which that one doesn't set
  const locked = s => mapLocked() || !!s.locked;
  const paneHidden = s => hiddenHandles.has(`${mid}/${s.id}`);
  const hiddenIn = id => [...hiddenHandles].filter(k => k.startsWith(`${id}/`)).map(k => k.slice(id.length + 1));
  function held(k) {                        // a point a hand can't move: a locked one's, or a corner welded to one
    const [id, n] = parse(k), s = surface(id);
    if (!s) return mapLocked();
    return locked(s) || (view === "to" && !Array.isArray(n) && welded(id, n).some(([o]) => surface(o) && locked(surface(o))));
  }
  function prune() {                        // a locked or hidden one's points leave the selection; a corner
    if (view === "all" || flat()) sel = new Set();
    const cur = surface(current);           // only welded to a locked one stays, so a move of its whole surface
    sel = new Set([...sel].filter(k => {    // is refused by the host instead of bending it. In Input, so do the
      const s = surface(parse(k)[0]);       // points of a surface showing another picture (Both keeps each stage's)
      return s ? !locked(s) && !paneHidden(s) && !(view === "from" && cur && s.input !== cur.input) : !mapLocked();
    }));
  }
  const visible = () => {                   // the surfaces this view draws: in Input, those showing its picture
    if (view === "all" || flat()) return [];
    const cur = surface(current);
    return (view === "to" || !cur ? surfaces() : surfaces().filter(x => x.input === cur.input)).filter(x => !paneHidden(x));
  };
  // a surface's soft edges as quads in this view's frame (0..1): each edge's strip of its input
  // region, taken back through the turn and flips onto the corner pin in the Output view
  function softZones(x) {
    const [l, r, t, b] = x.soft || [0, 0, 0, 0], strips = [];
    if (l > 0) strips.push([[0, 0], [l, 0], [l, 1], [0, 1]]);
    if (r > 0) strips.push([[1 - r, 0], [1, 0], [1, 1], [1 - r, 1]]);
    if (t > 0) strips.push([[0, 0], [1, 0], [1, t], [0, t]]);
    if (b > 0) strips.push([[0, 1 - b], [1, 1 - b], [1, 1], [0, 1]]);
    const place = quadMap(x[view]);
    const toPin = ([u, v]) => {             // the shader turns, then flips, the pin's uv; undo that
      for (let i = 0; i < (x.turn || 0); i++) [u, v] = [1 - v, u];
      return [x.flip[0] ? 1 - u : u, x.flip[1] ? 1 - v : v];
    };
    return strips.map(q => q.map(p => place(...(view === "to" ? toPin(p) : p))));
  }
  function chosen() {                       // the points an edit moves: the selection, or the current surface
    if (sel.size) return [...sel].map(parse).map(([sid, n]) => (Array.isArray(n) ? [sid, ...n] : [sid, n]));
    if (focus === "mask" && view === "to" && mask(curMask)) return maskKeys(mask(curMask)).map(parse);
    const cur = surface(current);
    return cur && !paneHidden(cur) && !flat() ? [1, 2, 3, 4].map(n => [current, n]) : [];
  }
  function meshOut(s) {                     // its mesh points on the output, rows of [x, y]; null without a mesh
    const m = s.mesh;
    if (!m) return null;
    const f = quadMap(s.to), out = [];
    for (let r = 0; r <= m.rows; r++) {
      const row = [];
      for (let c = 0; c <= m.cols; c++) row.push(override[mkey(s.id, r, c)] || f(...m.points[r * (m.cols + 1) + c]));
      out.push(row);
    }
    return out;
  }
  const handled = m => (m.rows + 1) * (m.cols + 1) <= MESH_HANDLES_MOST;     // its points show, and can be worked on
  // where its rows ("rows") or columns ("cols") stand in the picture, 0 to 1 (mesh.py)
  const linesAt = (m, line) => m[`${line}_at`] || Array.from({length: m[line] + 1}, (_, i) => i / m[line]);
  const pointKey = (sid, m, r, c) => { const n = cornerOf(m, r, c); return n ? key(sid, n) : mkey(sid, r, c); };
  const gridOf = (m, n) => (Array.isArray(n) ? n : [[0, 0], [0, m.cols], [m.rows, m.cols], [m.rows, 0]][n - 1]);
  const cornerOf = (m, r, c) => ({"0,0": 1, [`0,${m.cols}`]: 2, [`${m.rows},${m.cols}`]: 3, [`${m.rows},0`]: 4})[`${r},${c}`];
  function welded(sid, n) {                 // the corners welded to corner n of surface sid: [[sid, n], ...]
    const out = [];
    for (const g of (local && local.welds) || []) if (g.some(([a, b]) => a === sid && b === n)) out.push(...g.filter(([a, b]) => a !== sid || b !== n));
    return out;
  }

  // ---- building
  function button(text, title, fn) {
    const b = el("button", {className: "small", textContent: text, title});
    b.onclick = fn;
    return b;
  }
  function labelled(text, input, title) {
    const l = el("label", {title});
    l.append(text, input);
    return l;
  }
  function build() {
    box = el("div", {className: "box", id: "mapping"});
    box.append(el("h2", {textContent: "Outputs"}));
    const head = el("div", {className: "map-head map-top"});
    const one = e => { e.classList.add("one-only"); return e; };      // there with an output open
    const back = button("◂ All outputs", "Every output's viewport over the picture (Esc)", () => { setView("all"); stage.focus({preventScroll: true}); });
    const over = canvasView.build(() => { if (box.offsetParent !== null) draw(); });
    over.picker.classList.add("all-only");
    picker = el("select", {className: "map-pick", ariaLabel: "Viewport Out", title: "The Viewport Out open here, and where it shows"});
    picker.onchange = () => pick(picker.value);
    swatchEl = el("span", {className: "swatch", title: "This Viewport Out's color, as All outputs draws it"});
    sizeEl = el("span", {className: "dim"});
    fitCheck = el("input", {type: "checkbox", className: "map-fit"});
    fitCheck.onchange = () => mid && edit([{op: "map_fit", id: mid, fit: fitCheck.checked}]);
    const fitLabel = labelled("Fit to a surface", fitCheck,
      "On, for a projector: corners, mesh, soft edges, masks, keystone and blending. Off, for an LED wall or a screen: the "
      + "first surface's viewport straight over the whole output. Nothing made is cleared");
    const choose = v => () => { setBoth(false); setView(v); };
    viewBtns = {from: button("Input", "The current surface's input picture, with the viewports on it", choose("from")),
                to: button("Output", "The output, with each surface's corner pin", choose("to")),
                camera: button("Camera", "Camera mapping: scan the projector with a camera, then mark the current surface's corners "
                               + "on the camera's picture and Apply: its corner pin and mesh follow the wall", choose("camera"))};
    bothBtn = button("Both", "The input above and the output below, each with its own zoom: work on either", () => setBoth(true));
    fitBtn = button("Fit", "Show the whole picture and every handle (F)", () => { fitView(); stage.focus({preventScroll: true}); });
    toggles = {edit: button("Edit", "Draw the outlines and handles on the output itself, the current surface highlighted (E)", () => flip("edit")),
               test_card: button("Test card", "Show the test card on every surface in place of its picture: it follows the corners as you drag them (T)", () => flip("test_card"))};
    keyBtns = {on: button("Keystone", "Show the keystone frame on the Output view: drag its corners and every surface and mask follows, "
                          + "a perspective correction of the whole output (a knocked or keystoned projector). Arrows nudge the picked corner", () => {
                 keyOn = !keyOn; kSel = null; draw(); }),
               reset: button("Reset frame", "Put the keystone frame back on the output's corners. It moves nothing (Ctrl+Z undoes a keystone, and a reset)",
                             () => mid && edit([{op: "map_keystone", id: mid, reset: true}])),
               lock: button("Lock keystone", "Nothing in this pane moves or resets the keystone while this is on; Undo takes the lock "
                          + "off before it reaches an earlier move. The Viewport Out's own lock leaves the keystone free; OSC "
                          + "and controllers still move it",
                          () => mid && edit([{op: "lock", id: mid, locked: !keyLocked(), part: "keystone"}]))};
    checkSel = el("select", {ariaLabel: "Blend check",
                             title: "Blend check: a flat color through the soft edges in place of the picture, to see the overlap on the wall. "
                                    + "White or gray should look even across the overlap; black shows only Black level"});
    checkSel.append(...["off", "white", "gray", "black"].map(c => new Option(`Blend check: ${c}`, c)));
    checkSel.onchange = () => mid && send(CFG.control.param.replace("{instance}", mid).replace("{param}", "blend_check"), checkSel.value);
    snapBtn = button("Snap", "A dragged corner lands on another surface's corner nearby, or on the output's edges and centre "
                     + "(in Input and All outputs, the picture's and the other viewports' edges). "
                     + `${MAC ? "Cmd" : "Ctrl"} pressed during a drag stops it`, () => {
      snapOn = !snapOn;
      localStorage.setItem("lumensynth.mapping.snap", snapOn ? "on" : "off");
      drawSnap();
    });
    drawSnap();
    fullBtn = button("Fill window", "The Outputs window alone on the whole window (View > Outputs); again, or Esc: back to the panes",
                     () => setFull(!full));
    fullBtn.classList.add("map-fill");
    fullBtn.onmousedown = e => e.preventDefault();    // no focus: Space never presses it again
    const folds = [["Lists", "show-left", "The outputs, and this one's surfaces and masks"], ["Settings", "show-right", "The settings of what is picked"]]
      .map(([text, shown, title]) => {      // a narrow pane: the side columns fold away behind these
        const b = button(text, title, () => {
          for (const other of ["show-left", "show-right"]) box.classList.toggle(other, other === shown && !box.classList.contains(shown));
        });
        b.classList.add("map-fold");
        return one(b);
      });
    const sep = () => el("span", {className: "sep"});
    head.append(...[back, swatchEl, picker, sep(), viewBtns.from, viewBtns.to, bothBtn, viewBtns.camera, sep()].map(one),
                over.picker, snapBtn, sep(), fitBtn,
                ...[["Undo", "Z", "take back"], ["Redo", "Y", "do again"]].map(([text, k, does]) => {
                  const b = button(text, `${text} (${MAC ? "Cmd" : "Ctrl"}+${k}): ${does} the last thing done in the Outputs window, on any output`,
                                   () => undoRedo(`outputs_${text.toLowerCase()}`));
                  b.classList.add("map-undo");      // there with no output left too, to bring one back
                  return b;
                }),
                sizeEl, el("span", {className: "gap"}), ...folds, fullBtn);
    const body = el("div", {className: "map-body"});
    ({stage, frame, clip, img, live, none, svg, bars} = buildStage());
    mainStage = stage;
    frame.insertBefore(over.shade, svg);
    mainWrap = stageWrap(stage, "Output: where each surface lands");
    list = el("ul", {className: "map-list map-surfaces", tabIndex: -1});     // a picked row gives it the focus
    list.ondblclick = e => {                // on the list: the first click may have rebuilt the rows
      const name = e.target.closest(".name");
      if (name) rename(name.closest("li").dataset.sid);
    };
    lockNote = el("div", {className: "row map-locknote", hidden: true});
    lockNote.append(el("span", {textContent: "🔒 This Viewport Out is locked"}),
                    button("Unlock", "Unlock this Viewport Out (saved in the patch)",
                           () => mid && edit([{op: "lock", id: mid, locked: false}])));
    const listButtons = el("div", {className: "row"});
    listKeys = {add: button("Add", "A new surface: all of picture 1 over the whole output", () => add({})),
                copy: button("Duplicate", `A copy of the current surface (${MAC ? "Cmd" : "Ctrl"}+D)`,
                              () => current && add({copy: current})),
                remove: button("Delete", "Remove the current surface (Delete; Ctrl+Z brings it back)", removeSurface),
                up: button("↑", "Draw the current surface earlier (under the others)", () => reorder(-1)),
                down: button("↓", "Draw the current surface later (over the others)", () => reorder(1))};
    listButtons.append(...Object.values(listKeys));
    fields = {name: el("input", {type: "text", className: "map-title", ariaLabel: "Name",
                                 title: "The surface's name: click to rename (its id stays its OSC address)"}), input: el("input", {type: "number", min: 1, max: 64, step: 1}),
              flipH: el("input", {type: "checkbox"}), flipV: el("input", {type: "checkbox"}),
              turn: button("Cycle corners", "Turn the picture a quarter turn clockwise inside its corners", () => current && edit([{op: "map_cycle", id: mid, surface: current}])),
              rotate: el("input", {type: "number", value: 90, step: 1}), scale: el("input", {type: "number", value: 110, min: 1, step: 1}),
              soft: ["Left", "Right", "Top", "Bottom"].map(side => el("input", {type: "number", className: "soft-in", min: 0, max: 50, step: 1, title: `${side} soft edge, % of the viewport`}))};
    fields.soft.forEach(f => {
      f.onchange = () => current && edit([{op: "map_surface", id: mid, surface: current,
                                           soft: fields.soft.map(g => Math.min(Math.max(Number(g.value) || 0, 0), 50) / 100)}]);
    });
    fields.name.onchange = () => current && edit([{op: "map_surface", id: mid, surface: current, name: fields.name.value}]);
    fields.input.onchange = () => current && edit([{op: "map_surface", id: mid, surface: current, input: Number(fields.input.value)}]);
    const flip = () => current && edit([{op: "map_surface", id: mid, surface: current, flip: [fields.flipH.checked, fields.flipV.checked]}]);
    fields.flipH.onchange = fields.flipV.onchange = flip;
    const flips = el("div", {className: "row"});
    flips.append(labelled("Flip H", fields.flipH, "Mirror the picture left to right"),
                 labelled("Flip V", fields.flipV, "Mirror the picture top to bottom"), fields.turn);
    const turning = el("div", {className: "row"});
    turning.append(labelled("Rotate", fields.rotate, "Degrees; a positive angle turns clockwise"),
                   button("↻", "Turn the selection (or the current surface) clockwise about its center", () => transform({rotate: Number(fields.rotate.value)})),
                   button("↺", "Turn it anticlockwise", () => transform({rotate: -Number(fields.rotate.value)})));
    const scaling = el("div", {className: "row"});
    scaling.append(labelled("Scale %", fields.scale, "Grow or shrink the selection (or the current surface) about its center"),
                   button("Scale", "Scale the selection by this much", () => transform({scale: Number(fields.scale.value) / 100})));
    const softRow = el("div", {className: "row"});
    softRow.append(el("span", {className: "dim", textContent: "Soft % L R T B",
                               title: "Soft edges: how far in from each side of its viewport the picture fades out, "
                                      + "through the Viewport Out's blend curve (its Blend parameters). Overlapping projectors' soft edges add up to even light"}),
                   ...fields.soft);
    blendBox = el("div", {className: "blend-list"});
    blendFields = {columns: el("input", {type: "number", min: 1, max: 16, step: 1, value: 2}),
                   rows: el("input", {type: "number", min: 1, max: 16, step: 1, value: 1}),
                   ox: el("input", {type: "number", min: 0, step: 1, placeholder: "15 %"}),
                   oy: el("input", {type: "number", min: 0, step: 1, placeholder: "15 %"}),
                   feet: el("input", {type: "text", placeholder: "e.g. 300x169, 280x175, 240x150"}),
                   align: el("select")};
    blendFields.align.append(...[["centre", "Middle"], ["start", "Top / left"], ["end", "Bottom / right"]]
      .map(([v, t]) => new Option(t, v)));
    Object.values(blendFields).forEach(f => { f.oninput = askBlendPlan; });
    blendFields.align.onchange = askBlendPlan;
    let feetOn = false;                     // footprints on or off: the overlap's unit changes, so back to the default
    blendFields.feet.oninput = () => {
      const on = blendFields.feet.value.trim() !== "";
      if (on !== feetOn) blendFields.ox.value = blendFields.oy.value = "";
      feetOn = on;
      askBlendPlan();
    };
    const blendRow = el("div", {className: "row"}), overlapRow = el("div", {className: "row"}), fitRow = el("div", {className: "row"});
    const feetRow = el("div", {className: "row"});      // unmatched projectors (#352)
    feetRow.append(labelled("On the wall", blendFields.feet, "Optional: each checked projector's picture on the wall, "
                            + "width x height in one unit (cm, say), in order. Then the overlap is in that unit. Without them, "
                            + "projectors of different sizes are laid out with their px the same size on the wall"),
                   labelled("Align", blendFields.align, "Where projectors of different heights (in a column: widths) line up"));
    blendRow.append(labelled("Across", blendFields.columns, "How many Viewport Outs side by side"),
                    labelled("Down", blendFields.rows, "How many rows of them"));
    overlapRow.append(el("span", {className: "dim", textContent: "Overlap px",
                                  title: "How far neighboring projectors overlap, in projector px: across (side by side) and down (rows). 10-20 % of a projector suits most rigs"}),
                      labelled("↔", blendFields.ox, "Overlap across, projector px"), labelled("↕", blendFields.oy, "Overlap down, projector px"));
    fitRow.append(button("Fit overlap", "Set the overlap so the picture keeps its shape on this canvas (square pixels)", () => blendFit("overlap")),
                  button("Fit canvas", "Set the canvas size so the picture keeps its shape at this overlap: one canvas px per projector px", () => blendFit("canvas")),
                  button("Blend", "Set the checked Viewport Outs' viewports and soft edges, in reading order: across, then down. "
                         + "Every surface of each takes its part (Ctrl+Z on a Viewport Out brings its own back)", blendSet));
    blendView = svgEl("svg", {class: "blend-preview", viewBox: "0 0 160 60"});
    blendSays = el("div", {className: "blend-says"});
    fields.mesh = el("input", {type: "checkbox"});
    fields.rows = el("input", {type: "number", min: 1, max: CFG.mapping.mesh_most, step: 1, value: 2});
    fields.cols = el("input", {type: "number", min: 1, max: CFG.mapping.mesh_most, step: 1, value: 2});
    fields.smooth = el("input", {type: "checkbox"});
    fields.flatten = button("Flatten", "Put the mesh's points back where the picture is flat; its rows and columns stay where they are in the picture",
                            () => meshEdit({reset: true}));
    fields.mesh.onchange = () => meshEdit(fields.mesh.checked
      ? {rows: Number(fields.rows.value) || 2, cols: Number(fields.cols.value) || 2, smooth: fields.smooth.checked} : {remove: true});
    fields.rows.onchange = fields.cols.onchange = () => surface(current) && surface(current).mesh
      && meshEdit({rows: Number(fields.rows.value), cols: Number(fields.cols.value)});
    fields.smooth.onchange = () => surface(current) && surface(current).mesh && meshEdit({smooth: fields.smooth.checked});
    const meshRow = el("div", {className: "row"}), meshSize = el("div", {className: "row"});
    meshRow.append(labelled("Mesh", fields.mesh, "Warp the surface with a grid of points inside its corners"),
                   labelled("Smooth", fields.smooth, "Curve the picture through the points instead of folding at them"), fields.flatten);
    const sized = what => `Typing a count keeps the mesh's shape and spaces the ${what} evenly. To add one in one place, Alt+click `
      + "the mesh on the Output view; to remove one, pick it with R or C and press Delete";
    meshSize.append(labelled("Rows", fields.rows, sized("rows")), labelled("Cols", fields.cols, sized("columns")));
    // Bend (#307): each edge's bow, % of the pin, outward positive; sets the mesh's points (8 x 8 smooth if none)
    fields.bend = ["Left", "Right", "Top", "Bottom"].map(side => el("input", {type: "number", className: "soft-in", min: -50, max: 50, step: 1, value: 0,
                                                                               title: `How far the ${side.toLowerCase()} edge bows out, % of the surface (negative: in)`}));
    const bendNow = bows => {
      bows.forEach((b, i) => { fields.bend[i].value = b; });
      meshEdit({bend: fields.bend.map(f => Math.min(Math.max(Number(f.value) || 0, -50), 50) / 100)});
    };
    fields.bend.forEach(f => { f.onchange = () => bendNow(fields.bend.map(g => g.value)); });
    const bendRow = el("div", {className: "row"}), bendPresets = el("div", {className: "row"});
    bendRow.append(el("span", {className: "dim", textContent: "Bend % L R T B",
                               title: "Bend the surface for a curved screen: each edge bows into an arc, and the mesh follows smoothly. "
                                      + "It sets the mesh's points (fine-tune them by hand after; Bend again replaces them)"}), ...fields.bend);
    fields.presets = [button("Cylinder", "Bow the top and bottom out alike: a screen curved left to right", () => bendNow([0, 0, 10, 10])),
                      button("Barrel", "Bow every edge out", () => bendNow([10, 10, 10, 10])),
                      button("Straight", "Every edge straight: the regular grid", () => bendNow([0, 0, 0, 0]))];
    bendPresets.append(...fields.presets);
    fields.reset = button("Reset corners", "Put the current surface back over the whole output, as one step of Undo. "
                          + "Its mesh, flips and turn stay as they are; welded corners come with it", resetCorners);
    const weldRow = el("div", {className: "row"});
    weldRow.append(button("Weld", "Join the selected corners of different surfaces: they move onto the first and then together", () => weld(true)),
                   button("Unweld", "Let the selected corners move alone", () => weld(false)), fields.reset);
    files = el("select", {title: "Mapping files: a calibration kept on its own, for any patch"});
    fileName = el("input", {type: "text", size: 10, placeholder: "name"});
    const fileRow = el("div", {className: "row"}), saveRow = el("div", {className: "row"});
    fileRow.append(files, button("Load", "Replace this Viewport Out's surfaces, size and blend parameters with the file's (Ctrl+Z undoes the surfaces)", loadFile));
    saveRow.append(fileName, button("Save", "Keep this Viewport Out's surfaces and size as a mapping file", saveFile));
    msg = el("div", {className: "bad"});
    const hint = el("div", {className: "hint"});                          // its steps: from CFG, in update
    pointFields = {x: el("input", {type: "number", className: "pt-in", step: 0.1}),
                   y: el("input", {type: "number", className: "pt-in", step: 0.1}),
                   what: el("div", {className: "dim pt-what"})};
    pointFields.x.onchange = pointFields.y.onchange = typePoint;
    const pointRow = el("div", {className: "row"});
    pointRow.append(labelled("X", pointFields.x, "The selected point's place across, in px of the view (output or input) from its left edge"),
                    labelled("Y", pointFields.y, "The selected point's place down, in px from the view's top edge"));
    maskPart = buildMasks();
    maskPart.title = el("h3", {textContent: "Masks"});
    listButtonRow = listButtons;
    keptNote = el("div", {className: "dim map-kept", hidden: true});
    straightRows = [flips, turning, scaling];
    screenLine = el("div", {className: "dim map-screen"});
    const left = el("div", {className: "map-left"}), listHead = el("div", {className: "row map-listhead"});
    const outputs = projectorList.element({pick: pickRow, open: id => open(id), changed: () => draw(), shown: shownPicture,
                                           takes: id => (view === "all" && scene && scene.takes[id]) || ""});
    listHead.append(el("h3", {textContent: "Outputs"}), outputs.add);
    left.append(listHead, outputs.state, outputs.list,
                ...[screenLine, el("h3", {textContent: "Surfaces"}), lockNote, list, listButtons, keptNote,
                    maskPart.title, maskList, maskPart.buttons].map(one));
    outTitle = el("span", {className: "map-outname"});
    outSize = el("span", {className: "dim"});
    const outHead = el("div", {className: "map-sidehead"}), outRow = el("div", {className: "row map-outtools"});
    outHead.append(outTitle, outSize);
    outRow.append(toggles.edit, toggles.test_card, checkSel);
    const outBox = el("div", {className: "map-out"});
    outBox.append(outHead, fitLabel, outRow);
    sideTitle = el("span", {className: "map-title"});
    sideOther = button("", "", () => {      // the projector's settings, and back to the surface's or mask's
      picked = !picked;
      if (!picked) { sel = new Set(); kSel = null; }
      draw();
    });
    const sideHead = el("div", {className: "map-sidehead"});
    sideHead.append(fields.name, sideTitle, sideOther);
    sects = {point: section("point", "Point", true, pointFields.what, pointRow)};
    surfaceBox = el("div", {className: "map-fields"});
    viewport = viewportControls(viewportEdit);
    sects.soft = section("soft", "Soft edge", false, softRow);
    sects.mesh = section("mesh", "Mesh", false, meshRow, meshSize, bendRow, bendPresets);
    sects.corners = section("corners", "Corners", false, weldRow);
    surfaceBox.append(section("viewport", "Viewport", true, viewport.el),
                      ...[section("input", "Input", true,
                                  labelled("Picture", fields.input, "Which of the Viewport Out's input pictures it shows (picture n)"), flips, turning, scaling),
                          sects.soft, sects.mesh, sects.corners].map(one));
    maskBox = el("div", {className: "map-fields"});
    maskBox.append(section("mask", "Mask", true, ...maskPart.fields));
    const keyRow = el("div", {className: "row"});
    keyRow.append(keyBtns.on, keyBtns.reset, keyBtns.lock);
    projBox = el("div", {className: "map-projector"});
    sects.keystone = section("keystone", "Keystone", true, keyRow);
    sects.blend = section("blend", "Blend helper", true, blendBox, blendRow, overlapRow, feetRow, blendView, blendSays, fitRow);
    projBox.append(sects.keystone, sects.blend,
                   section("file", "Mapping file", true, fileRow, saveRow));
    const side = el("div", {className: "map-side"});
    side.append(outBox, one(sideHead), one(sects.point), surfaceBox, one(maskBox), one(projBox));
    const middle = el("div", {className: "map-middle"});
    middle.append(mainWrap, el("div", {className: "map-nomapping", textContent:
      "No Viewport Out in this patch. + Add output adds one; the guide above does it step by step."}));
    body.append(left, middle, side);
    where = {wall: el("div", {className: "map-wall"}), view: el("div", {className: "map-what"}), moving: el("div", {className: "map-moving"})};
    const lines = el("div", {className: "map-where"});
    lines.append(where.wall, where.view, where.moving);
    const foot = el("div", {className: "map-foot"});
    foot.append(msg, hint);
    const wizard = mapWizard.element({screenOf, boxName, output: () => setView("to"), blend: showBlend,     // #963
                                      // in Both the output's corners are in sight whichever stage is worked on
                                      view: () => (other && other.stage.clientWidth ? "to" : view)});
    box.append(head, lines, wizard, buildCamera(), body, foot);
    box.hint = hint;
    // Filling the window there is no Take button in sight: a tick box or a menu changed with the mouse
    // gives the keys back to the stage, so that Space still Takes
    let byMouse = false, held = null;       // what had the focus as the press began
    box.addEventListener("pointerdown", () => { byMouse = true; held = document.activeElement; }, true);
    box.addEventListener("keydown", () => { byMouse = false; }, true);
    box.addEventListener("change", e => {
      if (full && byMouse && (e.target.tagName === "SELECT" || e.target.type === "checkbox")) stage.focus({preventScroll: true});
    });
    // and a press on a button or a menu that leaves the focus outside the window brings it here, so that
    // Ctrl+Z next is the window's Undo (#977); what has just opened, a color's picker, keeps the focus it took
    for (const kind of ["change", "click"]) box.addEventListener(kind, e => {
      const now = document.activeElement;       // (a field typed in changes as Tab goes on to the next)
      if ((kind === "click" || e.target.tagName === "SELECT") && !box.contains(now) && (now === document.body || now === held)) stage.focus({preventScroll: true});
    });
    $("parked").append(box);                // a pane: tiles places it
  }

  // A stage: the frame (its picture, with the outlines and handles on it) and its scrollbars
  function buildStage() {
    const s = {stage: el("div", {className: "map-stage", tabIndex: 0}), frame: el("div", {className: "map-frame"}),
               clip: el("div", {className: "clip"}), img: el("img", {alt: ""}), none: el("div", {className: "none"}),
               live: el("canvas", {hidden: true}), svg: svgEl("svg", {})};
    s.clip.append(s.img, s.live, s.none);
    viewerPanes.own({canvas: s.live, key: () => liveKey(s.stage),
                     drew: k => { s.live.drawn = k; s.live.style.visibility = k ? "" : "hidden"; }});
    s.frame.append(s.clip, s.svg);
    s.bars = {h: makeBar("x"), v: makeBar("y"), x: null, y: null};
    s.stage.append(s.frame, s.bars.h, s.bars.v);
    // Both: the stage pressed, wheeled over or focused becomes the one worked on, before its own
    // listeners hear of it; the other's keys and pointer do nothing
    for (const type of ["pointerdown", "wheel", "focus"]) s.stage.addEventListener(type, () => activate(s.stage), true);
    const own = fn => e => { if (s.stage === stage) fn(e); };
    s.stage.onkeydown = own(onKey);
    s.stage.addEventListener("pointerdown", own(onDown));
    s.stage.addEventListener("pointermove", own(onMove));
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) s.stage.addEventListener(type, own(onUp));
    // the press's own default (a text selection, the middle button's autoscroll) is stopped here, not
    // at pointerdown: that would keep mousedown from the menu bar, and letting go of Alt would open it
    s.stage.addEventListener("mousedown", e => {
      e.preventDefault();
      if (s.stage === stage && presses[1]) presses[1].count = e.detail;     // a double-click's second press: 2
      if (vdrag) vdrag.count = e.detail;
    });
    s.stage.addEventListener("contextmenu", e => {          // a right drag pans (#455); a Mac's Ctrl+click
      if (mouseNav.pan === "middle_right" || (e.button === 0 && e.ctrlKey)) e.preventDefault();
    });
    s.stage.addEventListener("wheel", e => (s.stage === stage ? onWheel(e) : e.preventDefault()), {passive: false});
    new ResizeObserver(() => {             // moved to another tile or window, or resized
      if (!s.stage.clientWidth || !s.stage.clientHeight) return;      // hidden: the view is left alone
      const shownAt = s.stage === stage ? placed : other && other.stage === s.stage ? other.placed : null;
      if (shownAt) shownAt.seen = true;    // nothing left in view: Fit
      afterLayout("mapping", () => { if (box.offsetParent !== null) draw(); });
    }).observe(s.stage);
    return s;
  }
  function stageWrap(stage, caption) {      // a stage, under what it shows (said in Both)
    const wrap = el("div", {className: "map-view"});
    wrap.append(el("div", {className: "map-caption", textContent: caption}), stage);
    return wrap;
  }

  // A section of the right column that folds, kept open or shut on this computer (#964)
  function section(name, title, open, ...parts) {
    const d = el("details", {className: "map-sect"}), head = el("summary", {textContent: title});
    const key = `lumensynth.mapping.sect.${name}`, kept = localStorage.getItem(key);
    d.open = kept ? kept === "open" : open;
    d.ontoggle = () => localStorage.setItem(key, d.open ? "open" : "shut");
    head.onmousedown = e => e.preventDefault();       // no focus: Space stays Take, never folds a section
    const body = el("div", {className: "map-sectbody"});
    body.append(...parts);
    d.append(head, body);
    return d;
  }

  function buildMasks() {                   // the masks (#71): their list's buttons, and the picked one's fields
    maskList = el("ul", {className: "map-list"});
    const buttons = el("div", {className: "row"});
    maskKeysRow = [button("Draw mask", "Click points on the output; Enter or clicking the first point closes it, Esc cancels", startDrawing),
                   button("Delete", "Remove the current mask (Ctrl+Z brings it back)", removeMask),
                   button("↑", "Earlier in the list", () => reorderMask(-1)),
                   button("↓", "Later in the list", () => reorderMask(1))];
    buttons.append(...maskKeysRow);
    maskFields = {name: el("input", {type: "text", size: 12}), feather: el("input", {type: "number", min: 0, step: 1}),
                  invert: el("input", {type: "checkbox"}), enabled: el("input", {type: "checkbox"}),
                  round: button("Round", "Round the selected points of the current mask (or all of them) with bezier handles", () => roundPoints(true)),
                  sharp: button("Sharp", "Make them sharp corners again", () => roundPoints(false))};
    const set = fields => curMask && edit([{op: "map_mask", id: mid, mask: curMask, ...fields}]);
    maskFields.name.onchange = () => set({name: maskFields.name.value});
    maskFields.feather.onchange = () => set({feather: Math.min(Math.max(Number(maskFields.feather.value) || 0, 0) / info.size[0], 1)});
    maskFields.invert.onchange = () => set({invert: maskFields.invert.checked});
    maskFields.enabled.onchange = () => set({enabled: maskFields.enabled.checked});
    const flags = el("div", {className: "row"}), points = el("div", {className: "row"});
    flags.append(labelled("Invert", maskFields.invert, "Keep only the inside"), labelled("On", maskFields.enabled, "Off: the mask does nothing"));
    points.append(el("span", {className: "dim", textContent: "Points"}), maskFields.round, maskFields.sharp);
    return {buttons, fields: [labelled("Name", maskFields.name, "The mask's name (its id stays its OSC address)"),
                              labelled("Feather px", maskFields.feather, "The soft edge's width across the mask's edge, in output px"),
                              flags, points]};
  }

  // ---- what it shows
  function show(v) {                        // v alone on the stage from here, not drawn yet
    if (other) single();
    if (v === view) return;
    view = v; sel = new Set(); drawing = null; shown = {src: null, frame: -1};
    if (v === "all") kSel = null;
    if (v === "camera") { scanAsked = null; askScan(); }
  }
  function setView(v) {
    if (dragging() || panning) return;
    if (other && ["to", "from"].includes(v)) {       // Both has this view: that stage is worked on
      activate(v === view ? stage : other.stage);
      return;
    }
    show(v);
    draw();
  }
  function open(id, sid = null) {           // one output, on its Output view: a double-click on it in All outputs
    if (dragging() || panning) return;
    pick(id, sid, true);
    if (view === "all") setView("to");
    stage.focus({preventScroll: true});
  }

  // ---- Both (#964): the input above the output
  function swapStages() {
    const mine = {view, stage, frame, clip, img, live, none, svg, bars, placed, fw, fh, sel, shown};
    ({view, stage, frame, clip, img, live, none, svg, bars, placed, fw, fh, sel, shown} = other);
    other = mine;
  }
  function activate(el) {                   // `el`, the other stage, is the one worked on from here
    if (!other || other.stage !== el || dragging() || panning || drawing) return;
    const typed = document.activeElement;   // a field half typed commits while it still means this stage's point
    if (typed && typed.tagName === "INPUT" && box.contains(typed)) typed.blur();
    swapStages();
    draw();
  }
  function single() {                       // back to one stage
    if (stage !== mainStage) swapStages();
    second.wrap.remove();
    other = null;
    box.classList.remove("map-both");
  }
  function setBoth(on) {
    if (on === !!other || dragging() || panning) return;
    drawing = null;
    if (on) {
      if (view === "camera" || view === "all") setView("to");
      const input = view === "from", mine = sel;       // the view worked on keeps its selection, and the focus
      second = second || buildStage();
      second.wrap = second.wrap || stageWrap(second.stage, "Input: what each surface takes of the picture");
      view = "to"; sel = input ? new Set() : mine; placed = null; shown = {src: null, frame: -1};
      other = {...second, view: "from", placed: null, fw: 1, fh: 1, sel: input ? mine : new Set(),
               shown: {src: null, frame: -1}};
      mainWrap.before(second.wrap);
      box.classList.add("map-both");
      if (input) swapStages();
    } else single();
    draw();
  }
  function drawOther() {                    // the stage not worked on, drawn as its own view has it
    if (!other.stage.clientWidth) return;   // out of sight (a narrow tile): drawn when it is back
    swapStages();
    try {
      placeFrame(...size());
      drawPicture();
      drawOverlay(true);
    } finally { swapStages(); }
  }

  // ---- the Camera view (#343)
  function buildCamera() {
    camBar = el("div", {className: "map-head map-cam"});
    camSel = el("select", {title: "The Camera In that sees the projector's picture (its format set to uncompressed)"});
    ptzSel = el("select", {title: "The PTZ module of that camera: it holds focus, exposure and white balance still while the scan runs, "
                                    + "and puts them back after. None: hold them on the camera yourself"});
    scanBtn = button("Scan", "Show the scan's patterns on this Viewport Out's output and read them through the camera "
                     + "(a minute or so; keep the room dark and still)", () => (scanning() ? scanCancel() : scanStart()));
    lightSel = el("select", {title: "What the scan lights: all of this Viewport Out's output, or only the box round the current surface's "
                                      + "corner pin (one projector's tile of an output a splitter shares), the rest black"});
    lightSel.append(new Option("Light: all", "all"), new Option("Light: this surface", "surface"));
    meshSel = el("select", {title: "The mesh Apply makes: how many rows and columns of points follow the wall"});
    meshSel.append(...[4, 8, 16, 32].map(n => new Option(`Mesh ${n} × ${n}`, n)));
    meshSel.value = 16;
    const markers = el("a", {href: "/api/scan/markers.png", target: "_blank", textContent: "Markers",
                             title: "The printed corner markers: print them, stick each on its corner of the surface, scan, then Detect"});
    camSays = el("span", {className: "dim"});
    camBar.append(camSel, ptzSel, lightSel, scanBtn,
                  button("Detect", "Find the printed corner markers in the scan's picture and put the corners on them", detectCorners),
                  markers, meshSel,
                  button("Apply", "Set the current surface's corner pin and mesh from the scan, so the picture lands inside these corners "
                         + "on the wall (one step: Ctrl+Z undoes it)", applyScan),
                  camSays);
    const projBar = el("div", {className: "map-head map-cam"});
    projList = el("span", {className: "map-projs"});
    setBtn = button("Scan all", "Scan the ticked projectors in turn, each while the others are black (a first pass flashes each "
                    + "white to find the ones the camera sees). Keep the camera still from the first to the last", () => setStart(false));
    resumeBtn = button("Resume", "Scan only the ticked projectors with no scan kept yet (after a cancel, or one that failed)", () => setStart(true));
    togetherBox = el("input", {type: "checkbox"});
    covBtn = button("Coverage", "Show where each ticked projector lights the camera picture, a color each, overlaps striped", () => {
      covOn = !covOn; covAsked = null; shown = {src: null, frame: -1}; draw(); });
    legend = el("span", {className: "dim"});
    targetIn = el("input", {type: "text", size: 9, value: "Screen", title: "The target's name: the picture several projectors share. "
                                                                         + "Each projector gets a surface for it (Apply to all again updates them)"});
    targetIn.onchange = () => { covFor = ""; draw(); };
    allBtn = button("Apply to all", "Drag the four corners onto the target on the Coverage picture, then: each ticked projector gets a "
                    + "surface showing its share of the picture, aimed at its part of the target, with soft edges where projectors "
                    + "overlap (one undo step per Viewport Out)", applyAll);
    blendSel = el("select", {title: "How Apply to all blends the overlaps: soft edges where each is a straight band, else blend maps "
                                    + "(auto); or always soft edges; or always blend maps"});
    for (const [v, t] of [["auto", "auto"], ["soft", "soft edges"], ["map", "blend map"]]) blendSel.append(el("option", {value: v, textContent: t}));
    blendBtn = button("Blend map", "Make a blend map for the ticked projectors' overlaps from their scans and their surfaces as they "
                      + "are now, however the surfaces were made: each projector fades across every overlap so the light there adds up "
                      + "(one undo step per Viewport Out)", blendMaps);
    clearBlendBtn = button("Clear blend map", "Take the blend map off the ticked projectors' Viewport Outs (one undo step each)", clearBlend);
    projBar.append(el("span", {className: "dim", textContent: "Projectors:"}), projList, setBtn, resumeBtn,
                   labelled("Faster: scan non-overlapping projectors together", togetherBox,
                            "Projectors whose light doesn't overlap on the camera picture show their patterns at the same time "
                            + "(a row takes two passes, odd then even); each camera pixel goes to the projector whose white flash lit it"),
                   covBtn,
                   labelled("Target", targetIn, "The target's name"), labelled("Blend", blendSel, "How the overlaps blend"),
                   allBtn, blendBtn, clearBlendBtn, legend);
    camWrap = el("div");
    camWrap.append(camBar, projBar);
    camWrap.style.display = "none";             // not hidden: .map-head's display wins over it
    return camWrap;
  }
  function projectors() {                   // a scan set's projectors: each Mapping, and each surface of one with several (a splitter's tiles)
    const out = [];
    for (const i of state.instances.filter(i => i.mapping)) {
      out.push({key: i.id, name: i.name});
      const ss = i.mapping.mapping.surfaces || [];
      if (ss.length > 1) for (const x of ss) out.push({key: `${i.id}/${x.id}`, name: `${i.name}: ${x.name || x.id}`});
    }
    return out;
  }
  function drawProjectors() {
    const all = projectors(), sig = JSON.stringify(all);
    projOn = new Set([...projOn].filter(k => all.some(x => x.key === k)));
    if (projList.dataset.sig !== sig) {
      projList.dataset.sig = sig;
      projList.replaceChildren(...all.map(x => {
        const box = el("input", {type: "checkbox", checked: projOn.has(x.key)});
        box.onchange = () => { if (box.checked) projOn.add(x.key); else projOn.delete(x.key); covAsked = null; draw(); };
        return labelled(x.name, box, `Scan ${x.name}${x.key.includes("/") ? " (the box round this surface's corner pin: one projector's tile)" : ""}`);
      }));
    }
    setBtn.disabled = resumeBtn.disabled = scanning() || !projOn.size || !camSel.value;
    togetherBox.disabled = scanning();
    allBtn.disabled = !covOn || !covInfo || !covInfo.camera_size || scanning();
    blendBtn.disabled = projOn.size < 2 || scanning();
    clearBlendBtn.disabled = !blendOwners().some(id => {
      const i = state.instances.find(x => x.id === id);
      return i && i.mapping && i.mapping.mapping.blend_map;
    });
    covBtn.classList.toggle("on", covOn);
    covBtn.disabled = !projOn.size;
    if (!projOn.size) covOn = false;
    legend.replaceChildren(...(covOn && covInfo ? covInfo.projectors.map(x => {
      const sw = el("span", {textContent: "■ " + x.name + ` ${Math.round(x.coverage * 1000) / 10} %  `});
      sw.style.color = x.colour;
      return sw;
    }) : []));
  }
  async function askCoverage() {
    const keys = [...projOn], want = keys.join(",") + "@" + covStamp;
    if (covAsked === want) return;
    covAsked = want;
    const r = await api("/api/scan", {action: "coverage", projectors: keys});
    if (covAsked !== want) return;
    covInfo = r.ok ? r.coverage : null;
    if (!r.ok) camSays.textContent = r.error || "";
    draw();
  }
  async function applyAll() {
    if (!covQuad || !projOn.size) return;
    const n = Number(meshSel.value);
    const r = await api("/api/scan", {action: "apply_all", projectors: [...projOn], quad: covQuad, target: targetIn.value, rows: n, cols: n,
                                      blend: blendSel.value});
    if (!r.ok) { camSays.textContent = r.error || "That can't apply"; return; }
    const how = r.blend === "map" ? `; ${r.overlaps.length} overlap${r.overlaps.length === 1 ? "" : "s"} blended by blend maps`
                                    + (blendSel.value === "auto" ? " (soft edges can't describe them)" : "")
              : r.blend === "soft" ? `; ${r.overlaps.length} overlap${r.overlaps.length === 1 ? "" : "s"} blended by soft edges` : "";
    const names = Object.fromEntries(projectors().map(x => [x.key, x.name])), pc = v => Math.round(v * 100);
    camSays.textContent = Object.entries(r.surfaces).map(([k, x]) => `${names[k] || k}: ${pc(x.span[0])}-${pc(x.span[2])} % across`
      + (x.soft.some(v => v > 0) ? `, soft ${x.soft.map(pc).join("/")} %` : "")).join("; ")
      + (r.outside.length ? `; not on the target: ${r.outside.map(k => names[k] || k).join(", ")}` : "")
      + how + (r.warnings.length ? `; ${r.warnings.join("; ")}` : "") + ". Ctrl+Z on a Viewport Out undoes its part";
  }
  async function blendMaps() {
    const r = await api("/api/scan", {action: "blend", projectors: [...projOn]});
    camSays.textContent = r.ok ? `A blend map for ${blendNames(r.mappings)}. Ctrl+Z on a Viewport Out undoes it` : r.error || "No blend map";
  }
  const blendNames = ids => ids.map(id => (state.instances.find(i => i.id === id) || {}).name || id).join(", ");
  const blendOwners = () => [...new Set([...projOn].map(k => k.split("/")[0]))];
  async function clearBlend() {
    const r = await api("/api/scan", {action: "clear_blend", mappings: blendOwners()});
    camSays.textContent = !r.ok ? r.error || "That can't clear" : r.mappings.length ? `Blend map cleared from ${blendNames(r.mappings)}`
                                                                    : "None of these has a blend map";
  }
  async function setStart(resume) {
    if (!mid) return;
    const r = await api("/api/scan", {action: "set", projectors: [...projOn], camera: camSel.value, ptz: ptzSel.value || null, resume,
                                     together: togetherBox.checked});
    if (!r.ok) { camSays.textContent = r.error || "The scan can't start"; return; }
    scanRun = r.scan;
    pollScan();
    draw();
  }
  const scanning = () => !!scanRun && ["ready", "flash", "latency", "scanning", "decoding"].includes(scanRun.state);
  function scanNames() {                    // the projectors of a set scanning now: a pass's together (#366)
    const names = scanRun.names || {}, keys = scanRun.group && scanRun.group.length ? scanRun.group : [scanRun.projector];
    const pass = (scanRun.passes || []).findIndex(p => p.includes(keys[0]));
    return keys.map(k => names[k] || "").filter(Boolean).join(" and ")
      + (scanRun.together && scanRun.passes && scanRun.passes.length && pass >= 0 ? ` (pass ${pass + 1} of ${scanRun.passes.length})` : "");
  }
  function choices(select, module, none) {  // a select of this patch's instances of a module, its pick kept
    const all = state.instances.filter(i => i.module_id === module), was = select.value;
    const sig = JSON.stringify([none, all.map(i => [i.id, i.name])]);
    if (select.dataset.sig !== sig) {
      select.dataset.sig = sig;
      select.replaceChildren(...(none ? [new Option(none, "")] : []), ...all.map(i => new Option(i.name, i.id)));
      if ([...select.options].some(o => o.value === was)) select.value = was;
    }
    return all.length;
  }
  async function askScan() {                // the kept scan's info (the current surface's own, else the whole output's), again after a scan
    const want = `${mid}/${current}`;
    if (!mid || scanAsked === want) return;
    scanAsked = want;
    const r = await api("/api/scan", {action: "info", mapping: mid, surface: current});
    if (want !== `${mid}/${current}`) return;
    scanInfo = r.ok ? r.info : null;
    if (!scanRun) { const st = await api("/api/scan", {action: "status"}); if (st.ok && st.scan) { scanRun = st.scan; if (scanning()) pollScan(); } }
    draw();
  }
  async function scanStart() {
    if (!mid) return;
    const r = await api("/api/scan", {action: "start", mapping: mid, camera: camSel.value, ptz: ptzSel.value || null,
                                      surface: lightSel.value === "surface" ? current : null});
    if (!r.ok) { camSays.textContent = r.error || "The scan can't start"; return; }
    scanRun = r.scan;
    pollScan();
    draw();
  }
  async function scanCancel() { const r = await api("/api/scan", {action: "cancel"}); if (r.ok) scanRun = r.scan; draw(); }
  function pollScan() {
    clearInterval(scanPoll);
    scanPoll = setInterval(async () => {
      let r;
      try { r = await api("/api/scan", {action: "status"}); } catch (err) { return; }
      scanRun = r.ok ? r.scan : null;
      if (!scanning()) {
        clearInterval(scanPoll); scanAsked = null; askScan(); covStamp = Date.now(); covAsked = null;
        camSays.textContent = !scanRun ? "" : scanRun.set ? setSays(scanRun) : scanRun.error ? scanRun.error : scanRun.state === "done"
          ? `Scanned: ${Math.round((scanRun.coverage || 0) * 1000) / 10} % of the camera's picture decoded. Now mark the surface's corners` : scanRun.state;
      }
      if (view === "camera") draw();
    }, 500);
  }
  function setSays(run) {                  // what a finished scan set did
    const names = run.names || {}, name = k => names[k] || k, list = ks => ks.map(name).join(", ");
    const parts = [];
    if (run.done.length) parts.push(`Scanned ${list(run.done)}`);
    if (run.kept.length) parts.push(`kept ${list(run.kept)}`);
    if (run.unseen.length) parts.push(`the camera doesn't see ${list(run.unseen)}`);
    for (const k in run.failed) parts.push(`${name(k)}: ${run.failed[k]}`);
    if (run.state === "cancelled") parts.push("cancelled");
    else if (run.state === "failed" && !parts.length) parts.push(run.error);
    return parts.join("; ");
  }
  async function detectCorners() {
    if (!mid) return;
    const r = await api("/api/scan", {action: "detect", mapping: mid, surface: current});
    if (!r.ok) { camSays.textContent = r.error || "No markers found"; return; }
    setQuad(r.quad); camSays.textContent = `Found the four markers: ${covOn ? "Apply to all" : "Apply"} to map to them`; draw();
  }
  async function applyScan() {
    if (!mid || !current || !camQuad) return;
    const n = Number(meshSel.value);
    const a = await api("/api/scan", {action: "apply", mapping: mid, surface: current, quad: camQuad, rows: n, cols: n});
    camSays.textContent = a.ok ? `Mapped ${surface(current) ? surface(current).name : "the surface"}: Ctrl+Z undoes it` : a.error || "That can't apply";
  }
  function drawCamera() {                   // the Camera view's bar, picture and corners
    const cams = choices(camSel, "camera_in", null);
    choices(ptzSel, "ptz", "PTZ: none");
    const s = surface(current), key = `${mid}/${current}`;
    if (key !== camFor) {                   // a new surface: its corners as last applied, else a square in the middle
      camFor = key;
      camQuad = s && s.camera && Array.isArray(s.camera.quad) ? s.camera.quad.map(p => p.slice())
        : [[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]];
      if (s && s.camera && s.camera.rows && [...meshSel.options].some(o => Number(o.value) === s.camera.rows)) meshSel.value = s.camera.rows;
    }
    scanBtn.textContent = scanning() ? "Cancel" : "Scan";
    scanBtn.disabled = !scanning() && !cams;
    if (scanning()) camSays.textContent = `${scanRun.state === "flash" ? "Finding the projectors" : scanRun.state === "latency" ? "Timing the camera"
      : scanRun.state === "decoding" ? "Decoding" : "Scanning"} ${scanRun.set ? scanNames() : scanRun.mapping || ""}: `
      + `${Math.round((scanRun.progress || 0) * 100)} %`;
    else if (!cams) camSays.textContent = "Add a Camera In that sees the projector (format: uncompressed) to scan";
    drawProjectors();
    if (covOn) { drawCoverage(); return; }
    const [w, h] = size();
    sizeEl.textContent = scanInfo ? `Camera ${w} × ${h}, ${Math.round(scanInfo.coverage * 1000) / 10} % decoded`
      + (scanInfo.surface ? `: ${surface(scanInfo.surface) ? surface(scanInfo.surface).name : scanInfo.surface}'s part` : "") : "No scan yet";
    placeFrame(w, h);
    none.textContent = scanInfo ? "" : "No scan of this Viewport Out yet: pick the camera that sees it, then Scan";
    img.hidden = !scanInfo;
    if (scanInfo) {
      Object.assign(img.style, {width: fw + "px", height: fh + "px", left: "0px", top: "0px"});
      const src = `/api/scan/view.png?mapping=${encodeURIComponent(mid)}&surface=${encodeURIComponent(current || "")}&v=${encodeURIComponent(scanInfo.when)}`;
      if (shown.src !== src) { shown = {src, frame: -1}; img.src = src; }
    }
    drawCamOverlay();
  }
  function drawCoverage() {                // several projectors' coverage in place of the surface's scan
    askCoverage();
    const has = covInfo && covInfo.camera_size;
    const [w, h] = has ? covInfo.camera_size : [16, 9];
    sizeEl.textContent = has ? `Camera ${w} × ${h}: lit ${Math.round(covInfo.lit * 1000) / 10} %, overlap ${Math.round(covInfo.overlap * 1000) / 10} %`
      + (covInfo.missing.length ? `; no scan yet of ${covInfo.missing.length}` : "") : "No scans of these projectors yet";
    placeFrame(w, h);
    none.textContent = has ? "" : "No scans of the ticked projectors yet: Scan all";
    img.hidden = !has;
    svg.replaceChildren();
    if (!has) return;
    Object.assign(img.style, {width: fw + "px", height: fh + "px", left: "0px", top: "0px"});
    const src = `/api/scan/coverage.png?projectors=${encodeURIComponent([...projOn].join(","))}&v=${covStamp}`;
    if (shown.src !== src) { shown = {src, frame: -1}; img.src = src; }
    const name = targetIn.value.trim() || "Target";
    if (covFor !== name) {                  // the target's corners as last applied, else most of the picture
      covFor = name;
      const s = state.instances.filter(i => i.mapping).flatMap(i => i.mapping.mapping.surfaces || [])
        .find(x => x.camera && x.camera.target === name && Array.isArray(x.camera.quad));
      covQuad = s ? s.camera.quad.map(p => p.slice()) : [[0.15, 0.25], [0.85, 0.25], [0.85, 0.75], [0.15, 0.75]];
    }
    drawCamOverlay();
  }
  const quadNow = () => (covOn ? covQuad : camQuad);
  function setQuad(q) { if (covOn) covQuad = q; else camQuad = q; }
  function drawCamOverlay() {
    svg.replaceChildren();
    showBars();
    if (!quadNow() || (!covOn && !surface(current))) return;
    const pts = quadNow().map(([x, y]) => [x * fw, y * fh]);
    const poly = svgEl("polygon", {points: pts.map(p => p.join(",")).join(" "), class: "surf current"});
    poly.dataset.camquad = "1";
    svg.append(poly);
    pts.forEach(([x, y], i) => {
      const c = svgEl("circle", {cx: x, cy: y, r: 7, class: "handle current" + (camDrag && camDrag.n === i + 1 ? " selected" : "")});
      c.dataset.camcorner = i + 1;
      const cx = pts.reduce((a, p) => a + p[0], 0) / 4, cy = pts.reduce((a, p) => a + p[1], 0) / 4;
      const d = Math.hypot(x - cx, y - cy) || 1;   // the number outside its corner
      const t = svgEl("text", {x: x + (x - cx) / d * 16, y: y + (y - cy) / d * 16, class: "camnum"});
      t.textContent = i + 1;
      svg.append(c, t);
    });
  }
  function camDown(e) {
    const t = e.target, [x, y] = at(e), q = quadNow();
    if (!q) return;
    if (!t.dataset.camcorner && !t.dataset.camquad) return;
    camDrag = {n: Number(t.dataset.camcorner || 0), x0: x, y0: y, x, y, from: q.map(p => p.slice()), ...dragStart(e)};
    stage.setPointerCapture(e.pointerId);
  }
  function camMove(e) {
    if (!camDrag) return;
    dragKeys(camDrag, e);
    [camDrag.x, camDrag.y] = at(e);
    camApply();
  }
  function camApply() {
    const clamp = v => Math.min(Math.max(v, 0), 1);
    let [dx, dy] = travel(camDrag);
    if (!camDrag.n) {                       // the whole quad: kept on the picture
      dx = Math.min(Math.max(dx, -Math.min(...camDrag.from.map(p => p[0]))), 1 - Math.max(...camDrag.from.map(p => p[0])));
      dy = Math.min(Math.max(dy, -Math.min(...camDrag.from.map(p => p[1]))), 1 - Math.max(...camDrag.from.map(p => p[1])));
    }
    setQuad(camDrag.from.map((p, i) => (!camDrag.n || camDrag.n === i + 1 ? [clamp(p[0] + dx), clamp(p[1] + dy)] : p)));
    drawCamOverlay();
  }
  function camUp() { if (camDrag) { camDrag = null; drawCamOverlay(); } }
  function setMapping(id) {
    if (id === mid || dragging() || inflight || pending) return;     // not mid-drag: its gesture is this one's
    mid = id; sel = new Set(); current = null; local = null; shown = {src: null, frame: -1}; heard = undefined;
    views = Object.fromEntries(Object.entries(views).filter(([k]) => k.startsWith("all ")));     // one opened is fitted
    if (view !== "all") { placed = null; panning = null; }
    if (other) Object.assign(other, {sel: new Set(), placed: null, shown: {src: null, frame: -1}});
    drawing = null; kSel = null;            // a mask half drawn, and a corner picked, stay the last one's
    picked = true;
  }
  function follow(s) {                      // the Mapping picked (mappingList), unless
    setMapping(mappingList.follow(s));      // mid-drag: then this one stays, and stays picked (the pick is dropped)
    if (mid) mappingList.keep(mid);
    return s.instances.find(i => i.mapping && i.id === mid) || null;
  }
  function update(s) {
    if (!box) build();
    state = s;
    const gone = mid !== null && !s.instances.some(i => i.mapping && i.id === mid);
    if (s.patches_opened !== patchSeen) {   // another patch: all of it, fitted
      patchSeen = s.patches_opened;
      hiddenHandles.clear();
      views = {}; placed = null; panning = null;
      if (!dragging()) show("all");
    } else if (gone && !dragging()) show("all");      // the one open was removed
    const inst = follow(s);
    drawPicker();
    box.classList.toggle("map-empty", !inst);
    mapWizard.update(s, inst);              // the steps under the lines (mapwizard.js)
    if (!inst) {
      setText(where.wall, "No Viewport Out in this patch");
      setText(where.view, ""); setText(where.moving, "");
      where.wall.classList.remove("live");
      swatchEl.hidden = true;
      return;
    }
    info = inst.mapping;
    setText(outTitle, inst.name); setTitle(outTitle, inst.name);
    setText(outSize, info.size.join(" × "));
    swatchEl.hidden = false;
    swatchEl.style.background = info.colour || "transparent";
    const keying = drag && drag.kind === "keystone";     // the host moves the points: show them as it does
    if (keying || (!drag && !vdrag && !inflight && !pending && polledAt > landedAt)) {     // OSC, another window
      const was = local, a = canvasEdit.ahead(s);
      local = JSON.parse(JSON.stringify(info.mapping)); override = {};
      if (a && a.mapping === mid && surface(a.surface)) surface(a.surface).from = a.points.map(([, x, y]) => [x, y]);
      if (was) followMesh(was);
    }
    if (!keying) kframe = (info.keystone || [[0, 0], [1, 0], [1, 1], [0, 1]]).map(p => p.slice());
    const added = before && surfaces().find(x => !before.has(x.id));
    if (added) { before = null; current = added.id; picked = true; sel = new Set([1, 2, 3, 4].map(n => key(added.id, n))); }
    const said = info.selected || null;     // picked elsewhere (another window): this pane follows
    const since = !telling && polledAt > toldAt;      // a poll from before that may still say the pick before it
    if (since && said !== heard) {
      if (said && said !== current && surface(said) && !drag && !vdrag) {
        current = said; sel = new Set(); picked = true;
        told = tellWhat()[0];               // following: nothing to tell (the window that picked it has its marks)
      }
      heard = said;
    }
    if (!surface(current)) current = surfaces().length ? surfaces()[0].id : null;
    const addedMask = beforeMasks && masks().find(x => !beforeMasks.has(x.id));
    if (addedMask) { beforeMasks = null; curMask = addedMask.id; focus = "mask"; picked = true; sel = new Set(maskKeys(addedMask)); }
    if (!mask(curMask)) { curMask = masks().length ? masks()[0].id : null; if (!curMask) focus = "surface"; }
    if (since && (info.selected || null) !== (current || null)) told = null;   // the host forgot it (a reload)
    forgetGone();
    if (other) { swapStages(); forgetGone(); swapStages(); }
    drawWhere();                            // said even while the pane is out of sight
    drawHint();
    const names = JSON.stringify(s.mappings || []);
    if (files.dataset.names !== names) {
      files.dataset.names = names;
      const was = files.value;
      files.replaceChildren(...(s.mappings || []).map(m => new Option(m)));
      if ((s.mappings || []).includes(was)) files.value = was;
    }
    drawBlend(s.instances.filter(i => i.mapping));
    afterLayout("mapping", () => { if (box.offsetParent !== null) draw(); });  // on screen (a layout read, after render's writes): draw
  }
  // A mesh point is named by its row and column, so when rows or columns have come or gone since
  // `was` (the mapping shown before), what was picked is named anew: the point at the same place in the
  // picture, or the nearest one left, the outer rows' among themselves; where only a corner is, nothing.
  // A row or column added here has its new point picked
  function followMesh(was) {
    const before = new Map(was.surfaces.map(s => [s.id, s.mesh])), lines = m => ["rows", "cols"].map(l => linesAt(m, l));
    const moved = new Map();
    for (const s of surfaces()) {
      const old = before.get(s.id);
      if (old && s.mesh && JSON.stringify(lines(old)) !== JSON.stringify(lines(s.mesh))) moved.set(s.id, [lines(old), lines(s.mesh)]);
    }
    if (!moved.size) return;
    const nearest = (to, from, n) => {
      const last = to.length - 1, near = (best, i) => (Math.abs(to[i] - from[n]) < Math.abs(to[best] - from[n]) ? i : best);
      if (n === 0 || n === from.length - 1) return n && last;
      return last > 1 ? to.slice(1, -1).map((_, i) => i + 1).reduce(near) : near(0, 1);
    };
    const now = k => {
      const [id, n] = parse(k), m = moved.get(id);
      if (!m || !Array.isArray(n) || !(n[0] < m[0][0].length && n[1] < m[0][1].length)) return k;
      const to = [0, 1].map(i => nearest(m[1][i], m[0][i], n[i]));
      return cornerOf(surface(id).mesh, ...to) ? null : mkey(id, ...to);
    };
    const renamed = ks => new Set([...ks].map(now).filter(k => k));
    sel = renamed(sel);
    if (other) other.sel = renamed(other.sel);
    if (lastMesh) lastMesh = now(lastMesh);
    const a = adding;
    if (!a || a.mid !== mid || !moved.has(a.sid)) return;
    adding = null;
    const m = surface(a.sid).mesh, at = linesAt(m, a.line);
    if (at.length !== a.at.length + 1 || view !== "to" || drag || current !== a.sid || focus !== "surface") return;
    const n = at.findIndex((t, i) => i >= a.at.length || Math.abs(t - a.at[i]) > 1e-9);
    lastMesh = a.line === "rows" ? pointKey(a.sid, m, n, a.other) : pointKey(a.sid, m, a.other, n);
    sel = new Set([lastMesh]);
    kSel = null;
    picked = true;
  }
  function forgetGone() {                   // the points the Mapping no longer has leave the selection
    sel = new Set([...sel].filter(k => {
      const [id, n] = parse(k), x = surface(id);
      if (Array.isArray(n)) return !!(x && x.mesh && n[0] <= x.mesh.rows && n[1] <= x.mesh.cols);
      const p = pointsOf(id);
      return p && n <= p.length;
    }));
  }
  // ---- where you are and what you are changing (MagicLumenSynth#956)
  // Where Mapping `inst` shows: its own window on a screen, else one of the Outputs its wires lead
  // to (a Combine's window, a Full Screen's), else who its picture is still sent to. {short: the
  // picker's words, at: where ("On screen 2"), does: what a drag does there, live: a screen or
  // window shows it now}; with none live, `at` is the whole line. It never says a wall is
  // unaffected while the Mapping is sent over something (#976): it always has a sender name (an
  // empty one is refused), so a receiver may be showing it.
  function screenOf(inst) {
    const wires = (state.graph && state.graph.wires) || [], outputs = new Set((state.outputs || []).map(o => o.id));
    const reached = new Map([[inst.id, 0]]);      // id -> wires between the Mapping and it
    for (const [id, far] of reached) for (const w of wires) if (w.from[0] === id && !reached.has(w.to[0])) reached.set(w.to[0], far + 1);
    const sends = !!inst.sends_over && !(inst.output && inst.output.error);   // nor when another Output has its name
    const places = [], gets = sends ? [`${inst.sends_over} receivers`] : [];
    const on = i => { const p = i.params.find(q => q.id === "on"); return !!(p && p.value); };
    for (const [id, far] of reached) {
      const out = outputs.has(id) && state.instances.find(i => i.id === id);
      if (!out) continue;
      const status = out.output || {}, win = status.projector || status.screen;
      if (win && win.showing) places.push({far, name: out.name, number: win.number || 0, full: !!out.full_screen});
      else if (id !== inst.id && (!out.full_screen || on(out))) gets.push(out.name);    // a Full Screen off sends nothing
    }
    const rank = p => (p.number ? 0 : p.full ? 1 : 2) * 1000 + p.far;      // a screen before a window, the nearest first
    const best = places.sort((a, b) => rank(a) - rank(b))[0];
    if (best) {
      const screen = best.number ? `screen ${best.number}` : best.full ? "a screen" : "";
      const does = `changes ${best.far > 1 ? "can show" : "show"} ${screen ? "on the wall" : "there"} now`;    // further: a module between may not pass it
      if (!best.far) return screen ? {short: screen, at: `On ${screen}`, does, live: true}
        : {short: "in a window", at: "In a window, on no screen of its own", does, live: true};
      return screen ? {short: `${screen} via ${best.name}`, at: `On ${screen} through ${best.name}`, does, live: true}
        : {short: `a window via ${best.name}`, at: `In ${best.name}'s window`, does, live: true};
    }
    const own = inst.output && inst.output.projector, asked = inst.mapping.mapping.screen;
    const still = !gets.length ? (inst.sends_over ? `${inst.sends_over} isn't sending it either (see Parameters)`
      : "It isn't sent over anything either")
      : `${listed(gets)} still ${sends || gets.length > 1 ? "get" : "gets"} your changes`;
    if (own && own.error) return {short: "no screen", at: `Not showing on a screen (${own.error}). ${still}`};
    if (!own && asked && asked.window) return {short: "opening", at: `Opening its window… ${still}`};
    return {short: "no screen", at: `On no screen. ${still}`};
  }
  const listed = names => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);
  function drawPicker() {                   // every Mapping, each with where it shows
    const all = state.instances.filter(i => i.mapping).map(i => [i.id, `${i.name}, ${screenOf(i).short}`]);
    const sig = JSON.stringify(all);
    if (picker.dataset.sig !== sig) {
      picker.dataset.sig = sig;
      picker.replaceChildren(...all.map(([id, text]) => new Option(text, id)));
    }
    if (picker.value !== (mid || "")) picker.value = mid || "";
    setHidden(picker, !all.length);
  }
  // The pick the node graph shares: output id, and its surface sid. front: as a node-graph click, which
  // brings the output's panes' tabs forward
  function pick(id, sid = null, front = false) {
    mappingList.select(id, sid, front).catch(() => { /* stopping */ });
    const drawn = document.querySelector(`#graph .node[data-id="${CSS.escape(id)}"]`);
    if (drawn && window.graphSelect) window.graphSelect([id]);     // its box highlighted, where the graph shows it
    update(state);
    if (mid === id && sid && surface(sid)) {
      current = sid; focus = "surface"; picked = true; sel = new Set();
      told = tellWhat()[0];                 // select() has told the host
    }
    projectorList.update(state);
    draw();
  }
  function shownPicture() {                 // the [id, port] of the picture shown, which a new output takes; null: none
    const into = ((state.graph && state.graph.wires) || []).filter(w => /^picture\d+$/.test(w.to[1]) && state.instances.some(i => i.mapping && i.id === w.to[0]));
    const cur = view !== "all" && surface(current);
    const wire = cur ? into.find(w => w.to[0] === mid && w.to[1] === `picture${cur.input}`)
                     : scene && into.find(w => w.from[0] === scene.picture);
    return wire ? [wire.from[0], wire.from[1]] : null;
  }
  function pickRow(id) {                    // a click on the Output list: in All outputs, a surface of it drawn there
    pick(id);
    const mine = view === "all" ? scene.regions.filter(r => r.mapping === id) : [];
    if (mine.length && !mine.some(r => r.current)) pick(id, mine[mine.length - 1].surface);
    stage.focus({preventScroll: true});
  }
  function boxName(id) {                    // the box wired in, as the node graph shows it: its Group's from outside
    const group = ((state.graph && state.graph.groups) || []).find(g => g.members.includes(id) && !g.members.includes(mid));
    const inst = state.instances.find(i => i.id === id);
    return group ? group.name : inst ? inst.name : id;
  }
  // What a drag or the arrows move: [the words, the surfaces that move (the rest are dimmed;
  // null: none are)]
  function moving() {
    if (view === "camera") return ["Moving: the four corners on the camera's picture", null];
    if (view === "all") return [movingViewport(), null];
    if (flat()) return [local.surfaces.length > 1       // said here too: a narrow pane folds the list's note away
      ? "Only the first surface is drawn; the rest are kept. Fit to a surface brings them back"
      : "Nothing to move: it is drawn straight. Fit to a surface gives it corners", null];
    if (drawing) return ["Drawing a mask: click its points, then Enter or the first point", null];
    if (view === "to" && keyOn && kSel) return [keyLocked() ? "Nothing moves: the keystone is locked"
      : `Moving: keystone corner ${kSel}, and with it every surface and mask`, null];
    if (mapLocked()) return ["Nothing moves: this Viewport Out is locked", null];    // but for the keystone, above
    const picked = new Map();               // owner id -> its picked points
    for (const k of sel) {
      const [id, n] = parse(k);
      picked.set(id, (picked.get(id) || []).concat([n]));
    }
    if (!picked.size) {                     // nothing selected: the arrows move the current mask or surface
      if (focus === "mask" && view === "to" && mask(curMask)) return [`Moving: ${mask(curMask).name}, the whole mask`, new Set()];
      const cur = surface(current);
      if (!cur) return ["Nothing to move: this Viewport Out has no surfaces", null];
      if (locked(cur)) return [`Nothing moves: ${cur.name} is locked`, null];
      if (paneHidden(cur)) return [`Nothing moves: ${cur.name}'s handles are hidden`, null];
      picked.set(current, [1, 2, 3, 4]);
    }
    if ([...picked].some(([id, ns]) => surface(id) && ns.some(n => !Array.isArray(n) && held(key(id, n)))))
      return ["Nothing moves: welded to a locked surface", null];
    const owners = [...picked].map(([id, ns]) => {
      const s = surface(id), m = s ? null : mask(id);
      const whole = s ? ns.filter(n => !Array.isArray(n)).length === 4 && ns.length === 4 : !!m && ns.length === m.points.length;
      return {id, ns, s, m, whole, name: (s || m || {name: id}).name};
    });
    const moves = new Set(owners.filter(o => o.s).map(o => o.id)), carried = new Set();
    if (view === "to") for (const o of owners) if (o.s) for (const n of o.ns) if (!Array.isArray(n))
      for (const [other, k] of welded(o.id, n)) if (!sel.has(key(other, k)) && !(picked.get(other) || []).includes(k) && surface(other)) {
        carried.add(other); moves.add(other);
      }
    let what;
    if (owners.length === 1) {
      const [o] = owners, [n] = o.ns;
      const part = o.whole ? (o.m ? "the whole mask" : view === "from" ? "all of its part of the picture" : "the whole surface")
        : o.ns.length > 1 ? `${o.ns.length} points` : o.m ? `point ${n}`
        : Array.isArray(n) ? `mesh point row ${n[0]}, column ${n[1]}` : cornerName(o.s, n);
      what = `${o.name}, ${part}`;
    } else {
      const names = owners.length > 3 ? `${owners.length} shapes` : listed(owners.map(o => o.name));
      what = owners.every(o => o.whole) ? names : `${owners.reduce((a, o) => a + o.ns.length, 0)} points on ${names}`;
    }
    const welds = carried.size ? `, and the corners welded to them on ${listed([...carried].map(id => surface(id).name))}` : "";
    const off = [...moves].filter(id => !isOn(`${id}_visible`)).map(id => surface(id).name);
    const dark = off.length ? `. ${listed(off)} ${off.length === 1 ? "is" : "are"} turned off: not on the wall` : "";
    return [`Moving: ${what}${welds}${dark}`, moves];
  }
  function movingViewport() {               // the same, in All outputs
    const inst = state.instances.find(i => i.id === mid), cur = surface(current);
    if (mapLocked()) return `Nothing moves: ${inst.name} is locked`;
    if (!cur) return `Nothing to move: ${inst.name} has no surfaces`;
    if (cur.locked) return `Nothing moves: ${cur.name} is locked`;
    const it = `${inst.name} / ${cur.name}`;
    if (scene.regions.some(r => r.current)) return `Moving: ${it}, its viewport`;
    return `Nothing to move here: ${it} ${scene.hidden.includes(mid) ? "is hidden (S and H in the list)"
      : isOn(`${current}_visible`) ? "takes another picture" : "is turned off"}`;
  }
  // corner n's name (CORNERS, as the Point box says it) while it still sits there, else its number
  // as the stage shows it: turned or folded over, "top left" would name another corner
  function cornerName(s, n) {
    const q = s[view], cx = (q[0][0] + q[1][0] + q[2][0] + q[3][0]) / 4, cy = (q[0][1] + q[1][1] + q[2][1] + q[3][1]) / 4;
    const [x, y] = q[n - 1], sits = `${y < cy ? "top" : "bottom"}-${x < cx ? "left" : "right"}`;
    return sits === CORNERS[n - 1] ? `${sits.replace("-", " ")} corner` : `corner ${n}`;
  }
  const VIEW_MEANS = {to: "Output: where each surface lands on it.", from: "Input: which part of the picture each surface takes.",
                      camera: "Camera: mark the current surface's corners on what the camera sees."};
  function drawWhere() {                    // the three lines under the header; returns the surfaces that move
    const inst = state && state.instances.find(i => i.id === mid);
    if (!inst || !local) return null;
    const on = screenOf(inst), all = view === "all";
    const mine = param("blackout"), dark = state.blackout && state.blackout.on ? "black: Blackout is on"
      : mine && mine.value ? "the picture is black: this Viewport Out's blackout is on" : "";
    setText(where.wall, (all ? `${inst.name} · ` : "") + (dark ? `${on.live ? `${on.at}, but` : "On no screen, and"} ${dark}`
      : !on.live ? on.at
      : `${on.at}: ${view === "camera" ? "dragging these corners changes nothing until you press Apply" : on.does}`));
    where.wall.classList.toggle("live", !!on.live && !dark);
    setText(screenLine, on.live ? `${on.short === "in a window" ? "In a window" : on.at}: ${dark ? "black" : "live"}`
                                : on.short === "opening" ? "Opening its window…" : "On no screen");
    screenLine.classList.toggle("live", !!on.live && !dark);
    if (all) {
      scene = canvasView.look(state, mid, current);
      const n = scene.regions.length, shut = scene.regions.filter(r => r.locked).length;
      setText(where.view, `All outputs: their viewports over the picture. Picture: ${scene.picture ? boxName(scene.picture) : "none"}, `
        + `${n} viewport${n === 1 ? "" : "s"}${shut ? ` (${shut === n ? "all" : shut} locked)` : ""}.`);
      setText(where.moving, moving()[0]);
      return null;
    }
    const cur = surface(current), n = cur ? cur.input : 1;
    const wired = ((state.graph && state.graph.wires) || []).filter(w => w.to[0] === mid && /^picture\d+$/.test(w.to[1]));
    const wire = wired.find(w => w.to[1] === `picture${n}`);
    const label = n > 1 || wired.length > 1 ? `Picture ${n}` : "Picture";
    const means = flat() ? "Output: the viewport, straight over the whole output." : VIEW_MEANS[view];
    setText(where.view, `${means} ${label}: ${wire ? boxName(wire.from[0]) : "nothing is wired in"}.`);
    const [words, moves] = moving();
    setText(where.moving, words);
    return moves;
  }
  function drawBlend(all) {                 // the blend helper's Mappings, every one checked at first
    const fits = i => i.mapping.mapping.fit !== false;
    const sig = JSON.stringify(all.map(i => [i.id, i.name, i.mapping.size, i.mapping.input_size, fits(i)]));
    if (sig === blendSig) return;
    blendSig = sig;
    askBlendPlan();
    const was = blendIds;
    blendIds = new Set(all.filter(i => (blendFits[i.id] === fits(i) ? was.has(i.id) : fits(i))).map(i => i.id));
    blendFits = Object.fromEntries(all.map(i => [i.id, fits(i)]));
    blendBox.replaceChildren(...all.map(i => {
      const c = el("input", {type: "checkbox", checked: blendIds.has(i.id)});
      c.onchange = () => { if (c.checked) blendIds.add(i.id); else blendIds.delete(i.id); askBlendPlan(); };
      return labelled(i.name, c, `Blend ${i.name} with the others checked`);
    }));
  }
  // The blend helper's request: the checked Mappings in order, across and down, and the overlap
  // in projector px (empty fields: the host's default share), or a reason it can't be asked.
  function blendAsk() {
    const ids = state.instances.filter(i => i.mapping && blendIds && blendIds.has(i.id)).map(i => i.id);
    const columns = Math.round(Number(blendFields.columns.value)) || 1, rows = Math.round(Number(blendFields.rows.value)) || 1;
    if (!ids.length) return {why: "Check the Viewport Outs to blend"};
    if (columns * rows !== ids.length)
      return {why: `${columns} across × ${rows} down is ${columns * rows} Viewport Outs, but ${ids.length} ${ids.length === 1 ? "is" : "are"} checked`};
    const ask = {ids, columns, rows};
    if (blendFields.ox.value !== "" || blendFields.oy.value !== "")
      ask.overlap_px = [Math.max(Number(blendFields.ox.value) || 0, 0), Math.max(Number(blendFields.oy.value) || 0, 0)];
    const feet = blendFields.feet.value.trim();
    if (feet) {
      ask.footprints = feet.split(/[,;]/).map(f => f.trim()).filter(Boolean).map(f => f.split(/\s*[x×*]\s*/).map(Number));
      if (ask.footprints.length !== ids.length || ask.footprints.some(f => f.length !== 2 || !(f[0] > 0) || !(f[1] > 0)))
        return {why: `On the wall: give width x height for each of the ${ids.length} checked projectors, in order`};
    }
    if (blendFields.align.value !== "centre") ask.align = blendFields.align.value;
    return {ask};
  }
  function askBlendPlan() {                 // what the helper would do, asked of the host shortly after a change
    clearTimeout(blendTimer);
    blendTimer = setTimeout(async () => {
      const {ask, why} = blendAsk();
      const key = JSON.stringify([ask, state.canvas]);
      blendAsked = key;
      if (!ask) { blendPlan = null; drawBlendPlan(why); return; }
      const r = await api("/api/mapping", {action: "blend_plan", ...ask});
      if (blendAsked !== key) return;       // a newer request is on its way
      blendPlan = r.ok ? {...r.plan, ids: ask.ids} : null;
      if (r.ok && blendFields.ox.value === "" && blendFields.oy.value === "") {    // show the default as px
        blendFields.ox.value = Math.round(r.plan.overlap_px[0]);
        blendFields.oy.value = Math.round(r.plan.overlap_px[1]);
      }
      drawBlendPlan(r.ok ? null : r.error);
    }, 120);
  }
  const BLEND_HUES = ["#7fb4ff", "#ffb44a", "#8ee08e", "#ff8a7a", "#c99bff", "#5fd6d6", "#e6d36a", "#ff9bd2"];
  // The preview: the canvas, each checked Mapping's part on it (overlaps show darker where the
  // parts' fills add), and what the plan says of the picture's shape.
  function drawBlendPlan(why) {
    const [cw, ch] = state.canvas || [16, 9];
    const vw = 160, vh = Math.max(12, Math.min(90, vw * ch / cw));
    blendView.setAttribute("viewBox", `0 0 ${vw} ${vh}`);
    blendView.style.aspectRatio = `${vw} / ${vh}`;
    blendView.replaceChildren(svgEl("rect", {x: 0, y: 0, width: vw, height: vh, fill: "none", stroke: "#555"}));
    blendSays.classList.remove("warn");
    if (!blendPlan) { blendSays.textContent = why || ""; return; }
    blendPlan.parts.forEach((p, i) => {
      const [x0, y0, x1, y1] = p.region, hue = BLEND_HUES[i % BLEND_HUES.length];
      const inst = state.instances.find(q => q.id === blendPlan.ids[i]);
      blendView.append(svgEl("rect", {class: "part", x: x0 * vw, y: y0 * vh, width: (x1 - x0) * vw, height: (y1 - y0) * vh,
                                      fill: hue, stroke: hue}));
      const t = svgEl("text", {x: x0 * vw + 3, y: y0 * vh + 11});
      t.textContent = inst ? inst.name : blendPlan.ids[i];
      blendView.append(t);
    });
    blendFields.ox.disabled = blendPlan.parts.length > 0 && Number(blendFields.columns.value) <= 1;
    blendFields.oy.disabled = Number(blendFields.rows.value) <= 1;      // one row: nothing overlaps down
    const [ox, oy] = blendPlan.overlap_px, [sx, sy] = blendPlan.overlap;
    const pct = v => `${Math.round(v * 1000) / 10} %`;
    const worst = blendPlan.parts.reduce((a, p) => Math.abs(Math.log(p.stretch)) > Math.abs(Math.log(a)) ? p.stretch : a, 1);
    const unit = blendFields.feet.value.trim() ? "" : " px";
    const lines = [blendPlan.unmatched
      ? `Overlap ${Math.round(ox)} × ${Math.round(oy)}${unit} on the wall, each projector's part sized by its own ${unit ? "px" : "size"}.`
      : `Overlap ${Math.round(ox)} × ${Math.round(oy)} px (${pct(sx)} × ${pct(sy)} of each projector).`];
    if (Math.abs(worst - 1) < 0.005) lines.push("The picture keeps its shape.");
    else {
      lines.push(`On the wall the picture shows ${Math.round(100 / worst)} % as wide as it is: ${worst < 1 ? "stretched wide" : "squeezed narrow"}. `
                 + (blendPlan.overlap_fit ? `Fit overlap: ${blendPlan.overlap_fit[0]} × ${blendPlan.overlap_fit[1]}${unit}. ` : "")
                 + (blendPlan.canvas_fit ? `Fit canvas: ${blendPlan.canvas_fit[0]} × ${blendPlan.canvas_fit[1]}.` : ""));
      blendSays.classList.add("warn");
    }
    if (blendPlan.why) lines.push(blendPlan.why[0].toUpperCase() + blendPlan.why.slice(1) + ".");
    blendSays.textContent = lines.join(" ");
  }
  async function blendFit(what) {
    if (!blendPlan) return;
    if (what === "overlap") {
      if (!blendPlan.overlap_fit) { msg.textContent = blendPlan.why || "No overlap keeps the picture's shape here"; return; }
      [blendFields.ox.value, blendFields.oy.value] = blendPlan.overlap_fit;
      askBlendPlan();
    } else if (blendPlan.canvas_fit) {
      const [width, height] = blendPlan.canvas_fit;
      const r = await api("/api/canvas", {width, height});
      msg.textContent = r.ok ? "" : r.error || "The canvas can't be that size";
    } else msg.textContent = blendPlan.why || "No canvas keeps the picture's shape here";
  }
  function blendSet() {
    const {ask, why} = blendAsk();
    if (!ask) { msg.textContent = why; return; }
    edit([{op: "map_blend", ...ask}]);
  }
  function param(pid) {                     // a parameter of the Mapping shown, as the host state has it
    const inst = state && state.instances.find(i => i.id === mid);
    return inst && inst.params.find(q => q.id === pid);
  }
  function isOn(pid) {                      // a toggle as it is, or as just pressed (the state not yet back)
    const sent = flipped[`${mid}/${pid}`], p = param(pid);
    return sent && sent.at > Date.now() - 1000 ? sent.value : p ? !!p.value : true;
  }
  function flip(pid, hand = false) {        // hand: the eye's, refused for a locked surface
    if (!param(pid)) return null;
    const value = !isOn(pid);
    flipped[`${mid}/${pid}`] = {value, at: Date.now()};  // a second press before the state comes flips it back
    const address = CFG.control.param.replace("{instance}", mid).replace("{param}", pid);
    return hand ? api("/api/control", {address, args: [value ? 1 : 0], hand}) : send(address, value ? 1 : 0);
  }
  async function eye(sid) {
    const pid = `${sid}_visible`, asked = flip(pid, true);
    if (!asked) return;
    drawList();
    const r = await asked;
    if (!r.ok) { msg.textContent = "That surface is locked"; delete flipped[`${mid}/${pid}`]; drawList(); }
  }
  function tellWhat() {                    // what tell() sends: [its key, points, keystone]
    const points = view !== "to" || (keyOn && kSel) ? [] : [...sel].map(k => {
      const [sid, n] = parse(k);
      return Array.isArray(n) ? [sid, ...n] : [sid, n];
    });
    const keystone = keyOn && kSel ? kSel : null;
    return [JSON.stringify([mid, current, points, keystone]), points, keystone];
  }
  async function tell() {                   // the host highlights the current surface in edit mode,
    if (!mid) return;                       // with a crosshair on each point selected on the output
    const [now, points, keystone] = tellWhat();
    if (now === told) return;
    told = now; telling++;
    try { await api("/api/edit", {edits: [{op: "map_select", id: mid, surface: current, points, keystone}]}); } catch (err) { /* stopping */ }
    telling--; toldAt = performance.now();
  }
  function drawFit() {                      // what Fit to a surface shows and hides (the side column: drawSide)
    const on = fitted(), more = local.surfaces.length - 1;
    fitCheck.checked = on;
    fitCheck.disabled = mapLocked();
    for (const e of [viewBtns.camera, toggles.edit, checkSel, listButtonRow, maskPart.title, maskList, maskPart.buttons,
                     ...straightRows]) setHidden(e, !on);
    setHidden(keptNote, on || !info.kept);
    setText(keptNote, more > 0
      ? `Only the first surface is drawn. The other ${more === 1 ? "surface is" : `${more} surfaces are`} kept, with `
        + "the corners, soft edges and masks: Fit to a surface brings them back."
      : "Drawn straight. The corners, soft edges and masks made are kept: Fit to a surface brings them back.");
    if (on) return;
    keyOn = false; kSel = null; drawing = null;
  }
  function draw() {
    if (!box || !info || !local) return;
    if (view === "camera" && !fitted()) show("to");     // turned off under the Camera view
    box.classList.toggle("map-all", view === "all");
    drawFit();
    prune();
    tell();
    for (const v in viewBtns) viewBtns[v].classList.toggle("on", !other && v === view);
    bothBtn.classList.toggle("on", !!other);
    mainWrap.classList.toggle("active", stage === mainStage);
    if (other) second.wrap.classList.toggle("active", stage !== mainStage);
    for (const pid in toggles) { const p = param(pid); toggles[pid].classList.toggle("on", !!(p && p.value)); }
    keyBtns.on.classList.toggle("on", keyOn);
    keyBtns.on.hidden = keyBtns.reset.hidden = keyBtns.lock.hidden = view !== "to" || !fitted();
    keyBtns.lock.classList.toggle("on", keyLocked());
    keyBtns.reset.disabled = keyLocked();
    drawSnap();
    const check = param("blend_check");
    if (check && document.activeElement !== checkSel) checkSel.value = check.value;
    checkSel.classList.toggle("on", !!check && check.value !== "off");
    camWrap.style.display = view === "camera" ? "" : "none";
    if (view === "camera") {
      live.hidden = true;
      askScan();
      drawList(); drawFields(); drawPoint(); drawMaskList(); drawMaskFields(); drawSide(); drawHint();
      drawCamera();
      drawWhere();
      return;
    }
    if (view === "all") { drawAll(); return; }
    keyBtns.reset.hidden ||= !keyOn;
    const [w, h] = size();
    sizeEl.textContent = `${view === "to" ? "Output" : "Input"} ${w} × ${h}`
      + (view === "to" && fitted() && info.mapping.blend_map ? ", blend map" : "");
    drawList();
    drawFields();
    drawPoint();
    drawMaskList();
    drawMaskFields();
    drawSide();
    drawHint();
    placeFrame(w, h);
    drawPicture();
    drawOverlay();
    if (other) drawOther();
  }
  function drawAll() {                      // All outputs (#974): its lines first, which look at the scene
    drawWhere();
    const [w, h] = scene.size, takes = JSON.stringify(scene.takes);
    sizeEl.textContent = `Canvas ${w} × ${h}`;
    drawFields(); drawSide(); drawHint();
    placeFrame(w, h);
    drawPicture();
    svg.innerHTML = canvasSvg(scene, fw, fh);
    if (vdrag && vdrag.guides) drawGuides(vdrag.guides);
    canvasView.show(state, scene);
    if (takes !== takesSig) { takesSig = takes; projectorList.update(state); }     // "takes Bus 2" on its rows
  }
  // ---- the right column, the Snap button and the hints (#964)
  function sideMode() {                     // whose settings the right column holds
    if (view === "all") return "surface";
    if (!picked && view !== "camera") return "projector";
    if (view === "to" && focus === "mask" && mask(curMask)) return "mask";
    return surface(current) ? "surface" : "projector";
  }
  function drawSide() {
    const mode = sideMode(), cur = surface(current), m = focus === "mask" && view === "to" ? mask(curMask) : null;
    setHidden(fields.name, mode !== "surface");
    setHidden(sideTitle, mode === "surface");
    const whole = fitted() ? "Whole output" : "Mapping file";     // what the column holds with nothing picked
    setText(sideTitle, mode === "mask" ? mask(curMask).name : whole);
    setText(sideOther, mode === "projector" ? `◂ ${(m || cur || {}).name || ""}` : `${whole} ▸`);
    setTitle(sideOther, mode === "projector" ? "Back to its settings" : fitted()
             ? "The output's keystone, blend helper and mapping file (or press the empty stage)"
             : "The mapping file (or press the empty stage)");
    setHidden(sideOther, view === "camera" || (mode === "projector" && !m && !cur));
    setHidden(sects.point, flat() || (mode === "projector" && !(keyOn && kSel)));
    for (const k of ["soft", "mesh", "corners", "blend"]) setHidden(sects[k], !fitted());
    setHidden(surfaceBox, mode !== "surface");
    setHidden(maskBox, mode !== "mask");
    setHidden(projBox, mode !== "projector");
    setHidden(sects.keystone, view !== "to" || !fitted());
  }
  function showBlend() {                    // the wizard's "Show the blend helper" (#963): in sight, unfolded
    if (view === "camera" || view === "all") setView("to");
    picked = false; sel = new Set(); kSel = null;
    sects.blend.open = true;
    box.classList.remove("show-left");
    box.classList.add("show-right");        // a narrow pane's folded column
    draw();
  }
  function drawSnap() {
    snapBtn.classList.toggle("on", snapOn);
    snapBtn.setAttribute("aria-pressed", String(snapOn));
  }
  function drawHint() {                     // one line at the bottom; the rest of the keys on hovering it
    const n = CFG.mapping.nudge;
    let short, long;
    if (view === "camera") {
      short = "Scan, drag the four numbered corners onto the current surface on the camera's picture, then Apply (Ctrl+Z undoes it).";
      long = "Camera mapping: pick the Camera In that sees the projector (format: uncompressed) and its PTZ, then Scan. "
        + "Light: this surface scans only the box round its corner pin (one projector of several sharing an output). "
        + "Drag the four numbered corners onto the current surface's corners on the wall (1 top-left, then clockwise), "
        + "or stick the printed Markers on them and Detect. Apply sets its corner pin and mesh; Ctrl+Z undoes it.";
    } else if (view === "all") {
      const pans = mouseNav.pan === "middle_right" ? "right-drag" : "Alt+drag", free = viewportKeeps() ? "any shape" : "in its shape";
      short = `Drag a viewport to move it, an edge or a corner to resize it (Shift: ${free}). Double-click opens its output.`;
      long = `A dragged corner keeps the viewport in its output's shape while Lock shape is on. ${MAC ? "Cmd" : "Ctrl"} pressed during a drag `
        + `stops snapping, Shift keeps a move to one axis. Arrows nudge ${n.step} px (Shift ${n.shift}, Alt ${n.alt}). Middle or ${pans} pans, `
        + `the wheel ${mouseNav.wheel === "pan" ? "pans" : "zooms"}, F fits. Ctrl+Z / Ctrl+Y undo and redo the last output changed here, `
        + "E edit on the output, T test card.";
    } else if (flat()) {
      short = "Drawn straight: place the viewport by its numbers, or drag it in Input or All outputs. Fit to a surface gives it corners.";
      long = "For an LED wall or a screen. The wheel zooms, F fits, T shows the test card.";
    } else if (drawing) {
      short = long = "Drawing a mask: click its points; clicking the first closes it, Esc cancels, Backspace drops the last.";
    } else {
      const pans = mouseNav.pan === "middle_right" ? "right-drag" : "Alt+drag";
      short = `Drag a corner or a surface. Middle or ${pans} pans, the wheel ${mouseNav.wheel === "pan" ? "pans" : "zooms"}, F fits, arrows nudge.`;
      long = `Drag corners or a surface; Shift-click adds; drag the background to select. `
        + `Once a drag is under way, Shift keeps it to one axis and ${MAC ? "Cmd" : "Ctrl"} stops snapping. `
        + `Arrows nudge ${n.step} px (Shift ${n.shift}, Alt ${n.alt}), Tab steps through the points, `
        + `${MAC ? "Cmd" : "Ctrl"}+arrows pick the one beside. On the current surface's mesh, Alt+click or a double-click adds a row or `
        + `column there; R / C select a point's, and Delete removes it. `
        + `Ctrl+Z / Ctrl+Y, E edit on the output, T test card. `
        + `Draw mask: click points, Enter or the first point closes, Esc cancels. `
        + `To tune a blend: Blend check: white on every projector, then the Blend parameters until the overlap disappears.`;
    }
    setText(box.hint, short);
    setTitle(box.hint, long);
  }
  // ---- filling the window (#964): View > Mapping, the pane's button, Esc
  function setFull(on) {
    if (!box || on === full || dragging() || panning) return;
    if (on && !tiles.lend("mapping", $("solo"))) return;
    if (!on) tiles.giveBack();
    full = on;
    document.body.classList.toggle("mapping-full", on);
    setText(fullBtn, on ? "Back to panes" : "Fill window");
    fullBtn.classList.toggle("on", on);
    box.classList.remove("show-left", "show-right");
    views = {}; placed = null;              // the picture as large as the new size allows
    if (other) other.placed = null;
    menubar.refresh();                      // View > Mapping's check
    draw();
    if (on) stage.focus({preventScroll: true});
  }
  // Esc steps back out once nothing else wants it (not a menu, a dialog or a text field): a mask half
  // drawn is dropped (onKey's, in the stage), then an open output goes back to All outputs, then the
  // window to its panes. Wherever the focus is while it fills the window, in a tile only from the stage;
  // the app's own Fullscreen stays (keys.js)
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || e.repeat || e.defaultPrevented || escBusy) return;
    if (!full && (!mid || view === "all" || !onStage(e))) return;
    e.preventDefault();
    if (drawing) { drawing = null; draw(); }
    else if (view !== "all") setView("all");
    else setFull(false);
  });
  // ---- the stage's view (#955)
  const pictureKey = () => (view === "all" ? `all ${size().join("x")} ${scene && scene.picture}` : view === "from" ? `from ${surface(current) ? surface(current).input : ""}` : view);
  function handlePoints() {                 // what Fit, the scrollbars and "nothing in view" count besides the frame
    if (view === "all") return scene ? scene.regions.flatMap(r => r.points) : [];
    if (view === "camera" || flat()) return [];     // the camera's corners stay on the picture
    if (view === "from") return visible().flatMap(s => s.from);
    const out = [];
    for (const s of surfaces().filter(x => !paneHidden(x))) {
      out.push(...s.to);
      const grid = meshOut(s);
      if (grid) for (const row of grid) out.push(...row);
    }
    for (const m of masks()) {
      out.push(...m.points);
      for (const h of m.handles || []) if (h) out.push(...h);
    }
    if (keyOn && kframe) out.push(...kframe);
    if (drawing) out.push(...drawing.points);
    return out;
  }
  // The frame, placed as this picture's view has it. A view follows the stage (Fit) until panned or
  // zoomed, then stays; while a drag moves something it holds still, whatever the stage does
  function placeFrame(w, h) {
    const sw = stage.clientWidth, sh = stage.clientHeight, key = pictureKey(), same = !!placed && placed.key === key;
    const held = same && dragging(), points = handlePoints();
    let v = placed;
    if (!held) {
      const kept = views[key] || (views[key] = {box: mapBox(points)});
      v = kept.box ? mapFit(w, h, sw, sh, kept.box) : kept;
    }
    let seen = !same || placed.seen;
    if (!held && sw && sh) {                // an undo, another patch or a resize left nothing in view: Fit
      const sees = mapSees(v, w * v.s, h * v.s, sw, sh, points);
      if (!sees && seen) { const box = mapBox(points); views[key] = {box}; v = mapFit(w, h, sw, sh, box); }
      else seen = sees;
    }
    placed = {key, s: v.s, x: v.x, y: v.y, w, h, sw, sh, seen};
    fw = Math.max(1, Math.round(w * v.s)); fh = Math.max(1, Math.round(h * v.s));
    Object.assign(frame.style, {left: v.x + "px", top: v.y + "px", width: fw + "px", height: fh + "px"});
    svg.setAttribute("width", fw); svg.setAttribute("height", fh);
    svg.setAttribute("viewBox", `0 0 ${fw} ${fh}`);
    const pans = mouseNav.pan === "middle_right" ? "right-drag" : "Alt+drag";
    const tip = `Show the whole picture and every handle (F); middle-drag or ${pans} pans, the wheel `
      + `${mouseNav.wheel === "pan" ? "pans" : "zooms"}, ${MAC ? "Cmd" : "Ctrl"} + and - zoom`;
    if (fitBtn.title !== tip) fitBtn.title = tip;
    showBars(points);
  }
  function moveView(v) {                    // a pan, zoom or scroll: the view stays where it is put
    views[placed.key] = {s: v.s, x: v.x, y: v.y};
    placed.seen = false;                    // moved away on purpose: no Fit for that
    draw();
  }
  function fitView() {                      // F, Ctrl+0, the Fit button: the picture and every handle
    if (!mid || !placed || dragging() || panning) return;
    views[pictureKey()] = {box: mapBox(handlePoints())};
    if (other) { swapStages(); views[pictureKey()] = {box: mapBox(handlePoints())}; swapStages(); }
    draw();
  }
  function zoomAt(clientX, clientY, factor) {     // about that point of the window
    if (!placed || !stage.clientWidth || dragging() || panning) return;
    const r = stage.getBoundingClientRect(), {w, h, sw, sh} = placed;
    moveView(mapZoom(placed, [unzoom(clientX - r.left), unzoom(clientY - r.top)], factor,
                     mapScale(w, h, sw, sh), mapFit(w, h, sw, sh, mapBox(handlePoints())).s));
  }
  function zoomBy(factor) {                 // Ctrl/Cmd + and -: about the stage's middle
    const r = stage.getBoundingClientRect();
    zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor);
  }
  function panBy(dx, dy) { moveView({s: placed.s, x: placed.x + dx, y: placed.y + dy}); }
  function onWheel(e) {                     // zooms about the pointer, or pans, as Mouse navigation says (#455)
    e.preventDefault();
    if (!placed || dragging() || panning) return;    // the view holds still under a drag
    if (wheelDoes(e, mouseNav) === "pan") {
      const [dx, dy] = wheelPan(e);
      return panBy(unzoom(dx), unzoom(dy));
    }
    const factor = Math.exp(-e.deltaY * 0.0015);
    if (zooming) { zooming.factor *= factor; zooming.e = e; return; }   // a trackpad's many: one a frame
    zooming = {e, factor};
    requestAnimationFrame(() => {
      const z = zooming;
      zooming = null;
      zoomAt(z.e.clientX, z.e.clientY, z.factor);
    });
  }
  function startPan(e, background) {
    panning = {x: e.clientX, y: e.clientY, from: {s: placed.s, x: placed.x, y: placed.y}, moved: false,
               clears: background && e.button === 0 && !drawing};       // a click there selects none
    stage.setPointerCapture(e.pointerId);
  }
  // Tab, R, C and Ctrl or Cmd+arrows pan to the first of the points they picked that is out of view, at
  // the same zoom and only as far as brings it well in: a point by the edge doesn't make the view jump
  function reveal(keys) {
    if (!placed || dragging()) return;
    const short = (v, length) => {          // how far to pan, along one axis
      if (v >= MAP_VIEW.bar && v <= length - MAP_VIEW.bar) return 0;
      const well = Math.min(MAP_VIEW.margin, length / 4);
      return Math.min(Math.max(v, well), length - well) - v;
    };
    for (const p of keys.map(placeOf)) {
      const dx = p ? short(placed.x + p[0] * fw, placed.sw) : 0, dy = p ? short(placed.y + p[1] * fh, placed.sh) : 0;
      if (dx || dy) { moveView({s: placed.s, x: placed.x + dx, y: placed.y + dy}); return; }
    }
  }
  // the scrollbars, as the node graph's (#635): there while the frame or a handle is out of view
  function showBars(points = handlePoints()) {
    if (!placed) return;
    const HANDLE = 8;                       // half a handle, px: one at the very edge still counts
    const span = (i, at, length) => {
      let lo = at, hi = at + length;
      for (const p of points) {
        const v = at + p[i] * length;
        if (p[i] < 0 || p[i] > 1) { lo = Math.min(lo, v - HANDLE); hi = Math.max(hi, v + HANDLE); }
      }
      return [lo, hi];
    };
    const x = mapReach(...span(0, placed.x, fw), placed.sw), y = mapReach(...span(1, placed.y, fh), placed.sh);
    bars.x = x; bars.y = y;
    for (const [bar, r, at, len] of [[bars.h, x, "left", "width"], [bars.v, y, "top", "height"]]) {
      if (bar.hidden !== !r) bar.hidden = !r;
      if (r) Object.assign(bar.firstChild.style, {[at]: r.at + 2 + "px", [len]: r.thumb - 4 + "px",
                                                  [at === "left" ? "right" : "bottom"]: "auto"});
    }
  }
  // a scrollbar (axis "x" or "y"): its thumb dragged moves the view; a press on its track pages that
  // way; the wheel over it scrolls it
  function makeBar(axis) {
    const across = axis === "x";
    const bar = el("div", {className: `map-scroll ${across ? "h" : "v"}`, hidden: true,
                           title: "Scroll to the rest (the wheel zooms over the picture and scrolls here)"});
    const thumb = el("div", {className: "thumb"});
    bar.append(thumb);
    const along = e => (across ? e.clientX : e.clientY);
    const length = () => (across ? placed.sw : placed.sh), now = () => (across ? placed.x : placed.y);
    const moveTo = (v, [lo, hi]) => {
      const to = Math.min(hi, Math.max(lo, v));
      moveView({s: placed.s, x: across ? to : placed.x, y: across ? placed.y : to});
    };
    // how far the view may go: the content's far edge to its near one, margin past each, or where it is
    const limits = r => [now() - (r.b - length()), now() - r.a];
    let thumbDrag = null;
    bar.addEventListener("pointerdown", e => {
      e.preventDefault(); e.stopPropagation();
      if (bar.parentNode !== stage) return;     // Both: the other stage's, while a mask is drawn on this one
      stage.focus({preventScroll: true});
      const r = bars && bars[axis];
      if (e.button !== 0 || !r || dragging() || panning) return;
      if (e.target !== thumb) {             // the track: a view's length that way
        const t = thumb.getBoundingClientRect(), before = along(e) < (across ? t.left : t.top);
        return moveTo(now() + (before ? 1 : -1) * length() * 0.9, limits(r));
      }
      thumbDrag = {from: along(e), at: now(), limits: limits(r),
                   per: (r.span - length()) / Math.max(1, r.track - r.thumb)};        // view px a thumb px
      bar.setPointerCapture(e.pointerId);
      thumb.classList.add("held");
    });
    bar.addEventListener("pointermove", e => {
      if (thumbDrag) moveTo(thumbDrag.at - unzoom(along(e) - thumbDrag.from) * thumbDrag.per, thumbDrag.limits);
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      bar.addEventListener(type, () => { thumbDrag = null; thumb.classList.remove("held"); });
    }
    bar.addEventListener("wheel", e => {
      if (e.ctrlKey) return;                // a trackpad's pinch: the stage's zoom
      e.preventDefault(); e.stopPropagation();
      if (bar.parentNode !== stage) return;
      const r = bars[axis];
      if (r && !dragging() && !panning) moveTo(now() - (e.deltaY || e.deltaX), limits(r));
    }, {passive: false});
    return bar;
  }
  // a stage's live picture (#952), asked of the Viewer feed by this key (viewer_feed.py): the
  // Mapping's output, or what is wired into the current surface's input; in All outputs the picture they
  // take. null: none for that stage now
  function liveKey(at) {
    const v = at === stage ? view : other && other.stage === at ? other.view : null, cur = surface(current);
    if (v === "all") return state && scene ? canvasView.feed(state, scene) : null;
    if (!mid || !v || v === "camera" || (v === "from" && !cur)) return null;
    return v === "to" ? `mapping:${mid}` : `mapping:${mid}/${cur.input}`;
  }
  function drawPicture() {
    const canvas = state.canvas;
    let src = null, text = "";
    if (view === "to") src = mid;
    else if (view === "all") { src = scene.picture; text = canvasView.empty(state, scene); }
    else {
      const cur = surface(current), port = cur ? `picture${cur.input}` : null;
      const w = ((state.graph && state.graph.wires) || []).find(w => w.to[0] === mid && w.to[1] === port);
      src = w ? w.from[0] : null;
      text = cur ? `Nothing is wired into picture ${cur.input}` : "";
    }
    none.textContent = src ? "" : text;
    img.hidden = true;                      // the Camera view's
    live.hidden = !src;
    if (!src) { live.drawn = null; return; }
    live.style.visibility = live.drawn === liveKey(stage) ? "" : "hidden";     // never another picture under these points
    if (view === "to") {                    // the wire shows the output fitted into the canvas: cut it out
      const [ow, oh] = info.size, k = Math.min(canvas[0] / ow, canvas[1] / oh);
      const sx = fw / (ow * k), sy = fh / (oh * k);
      Object.assign(live.style, {width: canvas[0] * sx + "px", height: canvas[1] * sy + "px",
                                 left: -(canvas[0] - ow * k) / 2 * sx + "px", top: -(canvas[1] - oh * k) / 2 * sy + "px"});
    } else Object.assign(live.style, {width: fw + "px", height: fh + "px", left: "0px", top: "0px"});
  }
  function drawOverlay(quiet) {             // quiet: the other stage's (Both), with the status lines left as they are
    prune();                                // a box drag may have taken in a locked surface's points
    svg.replaceChildren();
    showBars();                             // a drag past the edge brings them as it goes
    const moves = quiet ? moving()[1] : drawWhere();
    const order = visible().filter(x => x.id !== current).concat(visible().filter(x => x.id === current));
    for (const x of order) {
      const drawnBefore = svg.childElementCount;
      const pts = x[view].map(([px, py]) => [px * fw, py * fh]), cur = x.id === current, lock = locked(x);
      const poly = svgEl("polygon", {points: pts.map(p => p.join(",")).join(" "),
                                     class: "surf" + (cur ? " current" : "") + (lock ? " locked" : "")});
      poly.dataset.sid = x.id;
      svg.append(poly);
      const grid = view === "to" ? meshOut(x) : null;
      if (grid) {
        const m = x.mesh, line = ps => svgEl("polyline", {points: ps.map(([px, py]) => `${px * fw},${py * fh}`).join(" "), class: "meshline"});
        for (let r = 1; r < m.rows; r++) svg.append(line(grid[r]));
        for (let c = 1; c < m.cols; c++) svg.append(line(grid.map(row => row[c])));
        if (cur && !lock && handled(m)) {
          grid.forEach((row, r) => row.forEach(([px, py], c) => {
            if (cornerOf(m, r, c)) return;          // a corner: the pin's own handle
            const k = mkey(x.id, r, c);
            const h = svgEl("circle", {cx: px * fw, cy: py * fh, r: 4, class: "mhandle" + (sel.has(k) ? " selected" : "")});
            h.dataset.key = k;
            const t = svgEl("title", {});
            t.textContent = `${x.name}, mesh row ${r}, column ${c}`;
            h.append(t);
            svg.append(h);
          }));
        }
      }
      if (fitted()) for (const q of softZones(x))
        svg.append(svgEl("polygon", {points: q.map(([px, py]) => `${px * fw},${py * fh}`).join(" "), class: "soft"}));
      const label = svgEl("text", {x: pts[0][0] + 8, y: pts[0][1] + 16});
      label.textContent = (lock ? "🔒 " : "") + x.name;
      svg.append(label);
      if (!lock) pts.forEach(([px, py], i) => {       // a locked surface has no handles to take
        const k = key(x.id, i + 1);
        const c = svgEl("circle", {cx: px, cy: py, r: 6, class: "handle" + (cur ? " current" : "") + (sel.has(k) ? " selected" : "")
                                                            + (held(k) ? " held" : "")});
        c.dataset.key = k;
        const weldedHere = view === "to" && welded(x.id, i + 1).length > 0;
        if (weldedHere) svg.append(svgEl("circle", {cx: px, cy: py, r: 10, class: "weld"}));
        const t = svgEl("title", {});
        t.textContent = `${x.name}, corner ${i + 1}` + (weldedHere ? " (welded)" : "");
        c.append(t);
        svg.append(c);
        if (cur && view === "from") {       // its edges drag too (edgeAt)
          const [qx, qy] = pts[(i + 1) % 4];
          svg.append(svgEl("rect", {x: (px + qx) / 2 - 4, y: (py + qy) / 2 - 4, width: 8, height: 8, class: "vhandle"}));
        }
        if (cur) {
          const n = svgEl("text", {x: px + 9, y: py - 7, class: "corner"});
          n.textContent = i + 1;
          svg.append(n);
        }
      });
      if (moves && !moves.has(x.id)) for (const e of [...svg.children].slice(drawnBefore)) e.classList.add("other");
    }
    if (view === "to") drawMasks();
    if (view === "to" && keyOn && kframe) {    // the keystone frame, over everything
      const pts = kframe.map(([px, py]) => [px * fw, py * fh]);
      svg.append(svgEl("polygon", {points: pts.map(p => p.join(",")).join(" "), class: "keyframe"}));
      pts.forEach(([px, py], i) => {
        const c = svgEl("rect", {x: px - 7, y: py - 7, width: 14, height: 14, class: "khandle" + (kSel === i + 1 ? " selected" : "")});
        c.dataset.kcorner = i + 1;
        const t = svgEl("title", {});
        t.textContent = keyLocked() ? `Keystone corner ${i + 1}: locked (Lock keystone)`
          : `Keystone corner ${i + 1}: drag it, and the whole output follows`;
        c.append(t);
        svg.append(c);
      });
    }
    if (!quiet && drag && drag.guides) drawGuides(drag.guides);
    if (!quiet && vdrag && vdrag.guides) drawGuides(vdrag.guides);
    if (!quiet && drag && drag.kind === "box" && drag.moved) {
      const [x0, x1] = [drag.x0, drag.x].sort((a, b) => a - b), [y0, y1] = [drag.y0, drag.y].sort((a, b) => a - b);
      svg.append(svgEl("rect", {x: x0 * fw, y: y0 * fh, width: (x1 - x0) * fw, height: (y1 - y0) * fh, class: "boxsel"}));
    }
  }
  function drawGuides({x, y, corner, axis}) {   // what the drag snapped to (#960)
    const line = (x1, y1, x2, y2) => svg.append(svgEl("line", {x1, y1, x2, y2, class: "snapline"}));
    if (!corner || axis) {                  // an edge or the centre; held to an axis, in line with the corner
      if (x !== null) line(x * fw, -8, x * fw, fh + 8);
      if (y !== null) line(-8, y * fh, fw + 8, y * fh);
    }
    if (corner) svg.append(svgEl("circle", {cx: corner[0] * fw, cy: corner[1] * fh, r: 11, class: "snapring"}));
  }
  function maskPath(m) {                    // its outline as an SVG path: each edge a cubic through its handles
    const P = ([x, y]) => [x * fw, y * fh], pts = m.points.map(P), hs = m.handles || m.points.map(() => null);
    let d = `M${pts[0]}`;
    pts.forEach((p, i) => {
      const j = (i + 1) % pts.length;
      d += ` C${hs[i] ? P(hs[i][1]) : p} ${hs[j] ? P(hs[j][0]) : pts[j]} ${pts[j]}`;
    });
    return d + " Z";
  }
  function drawMasks() {
    const order = masks().filter(x => x.id !== curMask).concat(masks().filter(x => x.id === curMask));
    for (const m of order) {
      const cur = m.id === curMask && focus === "mask";
      const path = svgEl("path", {d: maskPath(m), class: "maskshape" + (cur ? " current" : "") + (m.invert ? " invert" : "") + (m.enabled ? "" : " off")
                                                        + (mapLocked() ? " locked" : "")});
      path.dataset.mid = m.id;
      svg.append(path);
      const label = svgEl("text", {x: m.points[0][0] * fw + 8, y: m.points[0][1] * fh - 8});
      label.textContent = m.name + (m.enabled ? "" : " (off)");
      svg.append(label);
      if (!mapLocked()) m.points.forEach(([px, py], i) => {
        const k = key(m.id, i + 1), h = m.handles && m.handles[i];
        if (cur && h) {
          for (const [w, [hx, hy]] of [["in", h[0]], ["out", h[1]]]) {
            svg.append(svgEl("line", {x1: px * fw, y1: py * fh, x2: hx * fw, y2: hy * fh, class: "ctl-line"}));
            const c = svgEl("circle", {cx: hx * fw, cy: hy * fh, r: 4, class: "ctl"});
            c.dataset.handle = `${m.id}/${i + 1}/${w}`;
            svg.append(c);
          }
        }
        const c = svgEl("circle", {cx: px * fw, cy: py * fh, r: 5, class: "handle maskpt" + (cur ? " current" : "") + (sel.has(k) ? " selected" : "")});
        c.dataset.key = k;
        const t = svgEl("title", {});
        t.textContent = `${m.name}, point ${i + 1}`;
        c.append(t);
        svg.append(c);
      });
    }
    if (drawing) {
      const pts = drawing.points.concat(drawing.hover ? [drawing.hover] : []).map(([x, y]) => `${x * fw},${y * fh}`);
      if (pts.length > 1) svg.append(svgEl("polygon", {points: pts.join(" "), class: "drawing"}));
      drawing.points.forEach(([x, y], i) => svg.append(svgEl("circle", {cx: x * fw, cy: y * fh, r: i ? 3 : 6, class: "drawing-pt"})));
    }
  }
  function drawMaskList() {
    for (const b of maskKeysRow) b.disabled = mapLocked();
    const sig = JSON.stringify([masks().map(x => [x.id, x.name, x.enabled, x.invert]), curMask, focus, mapLocked()]);
    if (sig === maskSig) return;
    maskSig = sig;
    maskList.replaceChildren(...masks().map(x => {
      const li = el("li", {className: x.id === curMask && focus === "mask" ? "current" : "", draggable: !mapLocked(),
                           title: `${x.id}: click to edit, drag to reorder`});
      const on = el("input", {type: "checkbox", checked: x.enabled, disabled: mapLocked(),
                              title: "On: the mask hides (or, inverted, keeps) its part"});
      on.onclick = e => e.stopPropagation();
      on.onchange = () => edit([{op: "map_mask", id: mid, mask: x.id, enabled: on.checked}]);
      li.append(on, el("span", {textContent: x.name}), el("span", {className: "in", textContent: x.invert ? "keeps inside" : "hides inside"}));
      li.onclick = () => { setView("to"); curMask = x.id; focus = "mask"; picked = true; sel = new Set(maskKeys(x)); draw(); };
      li.ondragstart = e => { draggedMask = x.id; e.dataTransfer.setData("text/x-mask", x.id); e.dataTransfer.effectAllowed = "move"; };
      li.ondragover = e => { if (draggedMask && draggedMask !== x.id) { e.preventDefault(); li.classList.add("over"); } };
      li.ondragleave = () => li.classList.remove("over");
      li.ondrop = e => {
        e.preventDefault(); li.classList.remove("over");
        const ids = masks().map(m => m.id), from = ids.indexOf(draggedMask);
        if (from < 0) return;
        ids.splice(from, 1);
        ids.splice(ids.indexOf(x.id) + (from <= ids.indexOf(x.id) ? 1 : 0), 0, draggedMask);
        draggedMask = null;
        edit([{op: "map_order", id: mid, masks: ids}]);
      };
      li.ondragend = () => { draggedMask = null; };
      return li;
    }));
  }
  function drawMaskFields() {
    const m = mask(curMask), idle = e => document.activeElement !== e;
    for (const f of Object.values(maskFields)) f.disabled = !m || mapLocked();
    if (!m) return;
    if (idle(maskFields.name)) maskFields.name.value = m.name;
    if (idle(maskFields.feather)) maskFields.feather.value = Math.round(m.feather * info.size[0] * 10) / 10;
    maskFields.invert.checked = m.invert;
    maskFields.enabled.checked = m.enabled;
  }
  // The row's icons: an eye, the four handles of a corner pin and a padlock; off ones struck through
  function icon(kind, off) {
    const svg = svgEl("svg", {viewBox: "0 0 16 16", "aria-hidden": "true"});
    const add = (tag, attrs) => svg.append(svgEl(tag, attrs));
    if (kind === "eye") {
      add("path", {d: "M1.5 8q6.5-7 13 0q-6.5 7-13 0z"});
      add("circle", {cx: 8, cy: 8, r: 1.8});
    } else if (kind === "handles") {
      add("rect", {x: 4, y: 4, width: 8, height: 8, ...(off ? {"stroke-dasharray": "2 2"} : {})});
      if (!off) for (const [cx, cy] of [[4, 4], [12, 4], [12, 12], [4, 12]]) add("circle", {cx, cy, r: 1.8, class: "pt"});
    } else {                                // the padlock: its shackle shut when locked
      add("rect", {x: 3.5, y: 7.5, width: 9, height: 6.5, class: off ? "" : "shut"});
      add("path", {d: off ? "M5.5 7.5v-2.5a2.5 2.5 0 0 1 5 0" : "M5.5 7.5v-2.5a2.5 2.5 0 0 1 5 0v2.5"});
    }
    if (off && kind !== "lock") add("path", {d: "M2 14L14 2"});
    return svg;
  }
  function rowButton(kind, off, pressed, title, fn) {
    const b = el("button", {type: "button", className: `row-${kind}${off ? " off" : ""}`, title});
    b.setAttribute("aria-pressed", pressed);
    b.append(icon(kind, off));
    b.onmousedown = e => e.preventDefault();         // the focus stays where it was, so no later key presses it again
    b.onclick = e => { e.stopPropagation(); if (renaming) renaming.end(false); fn(); };
    return b;
  }
  function toggleHandles(x) {
    const k = `${mid}/${x.id}`;
    if (hiddenHandles.has(k)) hiddenHandles.delete(k);
    else hiddenHandles.add(k);
    draw();
  }
  // ---- a name renamed in its row (#959)
  let renaming = null;                      // {mid, id, end(keep)} while a name is being typed
  function rename(id) {
    const s = surface(id), li = list.querySelector(`li[data-sid="${CSS.escape(id)}"]`);
    if (!s || !li || renaming) return;
    if (locked(s)) { msg.textContent = mapLocked() ? "This Viewport Out is locked" : `${s.name} is locked`; return; }
    const input = el("input", {type: "text", className: "rename", value: s.name, ariaLabel: "New name",
                               title: `Its id, ${id}, stays its OSC address`});
    const shown = li.querySelector(".name"), at = mid, draggable = li.draggable;
    const end = keep => {                   // once: removing the focused field fires its blur
      if (!renaming) return;
      renaming = null;
      const name = input.value.trim();
      input.replaceWith(shown);             // not a rebuild: a click on another row would lose its row
      li.draggable = draggable;
      if (keep && name && name !== s.name) edit([{op: "map_surface", id: at, surface: id, name}]);
    };
    renaming = {mid: at, id, end};
    shown.replaceWith(input);
    li.draggable = false;                   // a drag in the field selects its text
    input.onclick = e => e.stopPropagation();        // not the row's pick
    input.onblur = () => end(false);
    input.onkeydown = e => {
      if (e.key !== "Enter" && e.key !== "Escape") return;
      e.preventDefault(); e.stopPropagation();
      end(e.key === "Enter");
      list.focus({preventScroll: true});
    };
    input.focus();
    input.select();
  }
  function drawList() {
    for (const k of hiddenHandles)           // a removed surface's id goes to the next one added
      if (k.startsWith(`${mid}/`) && !local.surfaces.some(x => `${mid}/${x.id}` === k)) hiddenHandles.delete(k);
    const cur = surface(current), all = mapLocked();
    lockNote.hidden = !all;
    listKeys.add.disabled = listKeys.copy.disabled = listKeys.up.disabled = listKeys.down.disabled = all;
    listKeys.remove.disabled = all || !!(cur && cur.locked);
    const rows = surfaces().map(x => [x.id, x.name, x.input, isOn(`${x.id}_visible`), !!x.locked, paneHidden(x)]);
    if (renaming) {                         // a name being typed stays: the list catches up after
      const s = renaming.mid === mid && surface(renaming.id);
      if (s && !locked(s)) return;
      renaming.end(false);
    }
    const sig = JSON.stringify([mid, rows, current, all, fitted()]);
    if (sig === listSig) return;
    listSig = sig;
    list.replaceChildren(...surfaces().map(x => {
      const on = isOn(`${x.id}_visible`), shown = !paneHidden(x), shut = !!x.locked;
      const li = el("li", {className: (x.id === current ? "current" : "") + (on ? "" : " off"), draggable: !all && fitted(),
                           title: `${x.id}: click to edit, double-click the name to rename, drag to reorder `
                                  + "(later surfaces draw over earlier ones)"});
      li.dataset.sid = x.id;
      const see = rowButton("eye", !on, on, locked(x) ? `${x.name} is locked` : on ? `Turn ${x.name} off on the wall`
                            : `Turn ${x.name} on on the wall`, () => eye(x.id));
      see.disabled = locked(x);
      li.append(see,
                rowButton("handles", !shown, shown, shown ? `Hide ${x.name}'s outline and handles here (the wall stays as it is)`
                          : `Show ${x.name}'s outline and handles here`, () => toggleHandles(x)),
                rowButton("lock", !shut, shut, shut ? `Unlock ${x.name}` : `Lock ${x.name}: no drag, nudge, typed value, delete `
                          + "or eye in this pane (saved in the patch)",
                          () => edit([{op: "map_surface", id: mid, surface: x.id, locked: !shut}])),
                el("span", {className: "name", textContent: x.name}), el("span", {className: "in", textContent: `picture ${x.input}`}));
      li.onclick = () => { current = x.id; focus = "surface"; picked = true; sel = new Set([1, 2, 3, 4].map(n => key(x.id, n))); draw(); };
      li.ondragstart = e => { dragged = x.id; e.dataTransfer.setData("text/x-surface", x.id); e.dataTransfer.effectAllowed = "move"; };
      li.ondragover = e => { if (dragged && dragged !== x.id) { e.preventDefault(); li.classList.add("over"); } };
      li.ondragleave = () => li.classList.remove("over");
      li.ondrop = e => {
        e.preventDefault(); li.classList.remove("over");
        const ids = surfaces().map(s => s.id), from = ids.indexOf(dragged);
        if (from < 0) return;
        ids.splice(from, 1);
        ids.splice(ids.indexOf(x.id) + (from <= ids.indexOf(x.id) ? 1 : 0), 0, dragged);
        dragged = null;
        edit([{op: "map_order", id: mid, order: ids}]);
      };
      li.ondragend = () => { dragged = null; };
      return li;
    }));
  }
  function viewportEdit(what, value) {      // a number typed, Fill canvas, the 1:1 switch (#972), or its screen's size
    const cur = surface(current);
    if (!cur || !mid) return;
    if (what === "screen") return void projectorList.takeSize(mid, value);
    edit([{id: mid, surface: cur.id, ...(what === "pixels" ? {op: "map_surface", pixels: value}
      : {op: "map_points", which: "from", points: value.map(([x, y], i) => [i + 1, x, y])})}]);
  }
  function offScreen() {                    // its screen's [w, h] px, while its window shows there at another size; or null
    const {output} = state.instances.find(i => i.id === mid) || {}, own = output && output.projector;
    return (own && own.showing && own.fit) || null;
  }
  function drawFields() {
    const cur = surface(current), idle = e => document.activeElement !== e;
    const shut = !cur || locked(cur);
    viewport.show(cur ? {key: `${mid}/${cur.id}`, points: cur.from, size: info.input_size, output: info.size,
                         shape: viewportShape(cur, info.size, fitted()), pixels: cur.pixels, why: (info.no_one_to_one || {})[cur.id], screen: offScreen(), disabled: shut} : null);
    for (const f of Object.values(fields).flat()) f.disabled = shut;
    fields.rotate.disabled = fields.scale.disabled = false;
    if (!cur) return;
    if (fields.bend.for !== cur.id) { fields.bend.for = cur.id; fields.bend.forEach(f => { f.value = 0; }); }   // a tool, not its state
    if (idle(fields.name)) fields.name.value = cur.name;
    if (idle(fields.input)) fields.input.value = cur.input;
    fields.flipH.checked = cur.flip[0]; fields.flipV.checked = cur.flip[1];
    fields.turn.textContent = `Cycle corners (${(cur.turn || 0) * 90}°)`;
    const m = cur.mesh;
    fields.mesh.checked = !!m;
    fields.smooth.checked = !!(m && m.smooth);
    if (m && idle(fields.rows)) fields.rows.value = m.rows;
    if (m && idle(fields.cols)) fields.cols.value = m.cols;
    fields.flatten.disabled = !m || shut;
    fields.soft.forEach((f, i) => { if (idle(f)) f.value = Math.round((cur.soft || [0, 0, 0, 0])[i] * 1000) / 10; });
  }

  // ---- the selected point, typed in px (numeric corners, #318)
  const CORNERS = ["top-left", "top-right", "bottom-right", "bottom-left"];
  function onePoint() {                     // {what, xy (frame-relative), set(x, y)} of the one point picked, or null
    if (view === "to" && keyOn && kSel && kframe) {
      return {what: `Keystone frame: ${CORNERS[kSel - 1]}`, xy: kframe[kSel - 1], held: keyLocked(),
              set: (x, y) => edit([{op: "map_keystone", id: mid, points: [[kSel, x, y]]}])};
    }
    if (sel.size !== 1) return null;
    const [sid, n] = parse([...sel][0]), m = view === "to" ? mask(sid) : null, s = surface(sid);
    if (m && m.points[n - 1]) {
      return {what: `${m.name}: point ${n}`, xy: m.points[n - 1],
              set: (x, y) => edit([{op: "map_points", id: mid, mask: sid, points: [[n, x, y]]}])};
    }
    if (!s) return null;
    if (Array.isArray(n)) {
      const grid = meshOut(s), xy = grid && grid[n[0]] && grid[n[0]][n[1]];
      return xy ? {what: `${s.name}: mesh row ${n[0]}, col ${n[1]}`, xy,
                   set: (x, y) => edit([{op: "map_points", id: mid, surface: sid, which: "mesh", points: [[n[0], n[1], x, y]]}])} : null;
    }
    return {what: `${s.name}: ${CORNERS[n - 1]}${view === "from" ? " (viewport)" : ""}`, xy: s[view][n - 1],
            set: (x, y) => edit([{op: "map_points", id: mid, surface: sid, which: view, points: [[n, x, y]]}])};
  }
  const pxText = v => String(Math.round(v * 100) / 100);
  function drawPoint() {
    const p = onePoint(), [w, h] = size();
    pointFields.x.disabled = pointFields.y.disabled = !p || !!p.held;
    pointFields.what.textContent = p ? p.what : "Select one point to type its place";
    if (!p) { pointFields.x.value = pointFields.y.value = ""; return; }
    if (document.activeElement !== pointFields.x) pointFields.x.value = pxText(p.xy[0] * w);
    if (document.activeElement !== pointFields.y) pointFields.y.value = pxText(p.xy[1] * h);
  }
  async function typePoint() {
    const p = onePoint(), [w, h] = size(), x = Number(pointFields.x.value), y = Number(pointFields.y.value);
    if (!p || pointFields.x.value === "" || pointFields.y.value === "" || !isFinite(x) || !isFinite(y)) return drawPoint();
    const keying = view === "to" && keyOn && kSel, was = keying ? kframe[kSel - 1] : null;
    if (keying) kframe[kSel - 1] = [x / w, y / h];
    const r = await p.set(x / w, y / h);
    if (r && !r.ok) {                       // refused (a folded keystone frame): show it as it is
      if (keying && kframe) kframe[kSel - 1] = was;
      for (const f of [pointFields.x, pointFields.y]) f.blur();
      draw();
    }
  }

  // ---- edits
  function transform(how) {
    const points = chosen(), cur = surface(current);
    if (points.length && mid) edit([{op: "map_transform", id: mid, which: view, points, ...how}]);
    else if (cur && paneHidden(cur)) msg.textContent = `${cur.name}'s handles are hidden here`;
  }
  function meshEdit(how) {
    if (current && mid) edit([{op: "map_mesh", id: mid, surface: current, ...how}]);
  }
  function weld(on) {
    const corners = [...sel].map(parse).filter(([sid, n]) => !Array.isArray(n) && surface(sid));
    if (corners.length && mid && view === "to") edit([{op: on ? "map_weld" : "map_unweld", id: mid, points: corners}]);
    else msg.textContent = "Select corners on the Output view to weld or unweld them";
  }
  async function add(how) {
    before = new Set(surfaces().map(x => x.id));
    if (!(await edit([{op: "map_add", id: mid, ...how}])).ok) before = null;
  }
  function duplicate(e) {                   // Ctrl or Cmd+D (#959): a copy of the current surface
    if (!mid || dragging() || drawing || !fitted() || /^(text|number)$/.test(e.target.type)) return;
    if (view === "all") msg.textContent = "Open an output (double-click it) to duplicate a surface of it";
    else if (mapLocked()) msg.textContent = "This Viewport Out is locked: nothing is duplicated";
    else if (focus === "mask" && view === "to") msg.textContent = "A mask is picked: pick a surface to duplicate";
    else if (current) add({copy: current});
  }
  const WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]];       // corners 1 to 4 over the whole output
  function resetCorners() {                 // #959
    if (current && mid) edit([{op: "map_points", id: mid, surface: current, which: "to",
                               points: WHOLE.map((p, i) => [i + 1, ...p])}]);
  }
  function reorder(d) {
    const ids = surfaces().map(x => x.id), i = ids.indexOf(current), j = i + d;
    if (i < 0 || j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    edit([{op: "map_order", id: mid, order: ids}]);
  }
  function startDrawing() {
    if (!mid) return;
    setView("to");
    drawing = {points: [], hover: null};
    sel = new Set();
    stage.focus();
    draw();
  }
  async function finishDrawing() {
    const points = drawing ? drawing.points : [];
    drawing = null;
    if (points.length >= 3) {
      beforeMasks = new Set(masks().map(x => x.id));
      if (!(await edit([{op: "map_add", id: mid, mask: {points}}])).ok) beforeMasks = null;
    }
    draw();
  }
  function removeMask() {
    if (!curMask) return;
    sel = new Set([...sel].filter(k => parse(k)[0] !== curMask));
    edit([{op: "map_remove", id: mid, mask: curMask}]);
  }
  function reorderMask(d) {
    const ids = masks().map(x => x.id), i = ids.indexOf(curMask), j = i + d;
    if (i < 0 || j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    edit([{op: "map_order", id: mid, masks: ids}]);
  }
  function roundPoints(round) {             // Catmull-Rom handles: each a sixth of the way along its neighbours' chord
    const m = mask(curMask);
    if (!m) return;
    const picked = [...sel].map(parse).filter(([id]) => id === m.id).map(([, n]) => n - 1);
    const which = picked.length ? picked : m.points.map((_, i) => i), n = m.points.length;
    const handles = m.handles ? m.handles.map(h => h && h.map(p => p.slice())) : m.points.map(() => null);
    for (const i of which) {
      if (!round) { handles[i] = null; continue; }
      const [px, py] = m.points[i], [ax, ay] = m.points[(i + n - 1) % n], [bx, by] = m.points[(i + 1) % n];
      const tx = (bx - ax) / 6, ty = (by - ay) / 6;
      handles[i] = [[px - tx, py - ty], [px + tx, py + ty]];
    }
    edit([{op: "map_mask", id: mid, mask: m.id, handles: handles.some(h => h) ? handles : null}]);
  }
  function removeCurrent() {                // the Delete key: the mask or surface last picked, or a mesh's row or column
    if (!fitted()) return;                  // the one surface drawn stays
    if (focus === "mask" && view === "to") removeMask();
    else if ([...sel].some(k => Array.isArray(parse(k)[1]))) removeLine();     // never the surface with its points picked
    else removeSurface();
  }
  // ---- a mesh's rows and columns, one at a time (#961)
  function lineKeys(s, row, i) {            // the points of its row (or column) i
    const m = s.mesh;
    return Array.from({length: (row ? m.cols : m.rows) + 1}, (_, j) => (row ? pointKey(s.id, m, i, j) : pointKey(s.id, m, j, i)));
  }
  function removeLine() {                   // the whole row or column picked, one between the outer ones
    const [sid, [r, c]] = parse([...sel].find(k => Array.isArray(parse(k)[1]))), s = surface(sid), m = s && s.mesh;
    if (!m) return;
    const is = ks => sel.size === ks.length && ks.every(k => sel.has(k)), row = is(lineKeys(s, true, r));
    if (!row && !is(lineKeys(s, false, c))) {
      msg.textContent = "R or C picks a mesh point's whole row or column, and Delete then removes it";
      return;
    }
    const n = row ? r : c;
    if (n === 0 || n === m[row ? "rows" : "cols"]) { msg.textContent = "A mesh's outer rows and columns stay"; return; }
    // a point of the line before is picked next, not a corner where there is another: so that Delete
    // pressed again never takes the surface
    const along = Math.min(1, m[row ? "cols" : "rows"] - 1);
    sel = new Set([row ? pointKey(sid, m, n - 1, along) : pointKey(sid, m, along, n - 1)]);
    lastMesh = [...sel][0];
    edit([{op: "map_mesh", id: mid, surface: sid, [row ? "remove_row" : "remove_col"]: n}]);
  }
  // A press that didn't move on the mesh of the surface being worked on, with Alt or twice: a new point on
  // the nearest of its lines, where the pointer is, and the row or column through it that crosses that line
  async function addLine({sid, x, y}) {
    const s = surface(sid), m = s && s.mesh;
    if (!m || view !== "to" || flat() || !handled(m) || paneHidden(s)) return;          // no handles: no clicks
    const grid = meshOut(s).map(row => row.map(([px, py]) => [px * fw, py * fh])), p = [x * fw, y * fh];
    const nearest = lines => lines.map((l, i) => [farFrom(p, l), i]).reduce((a, b) => (b[0] < a[0] ? b : a));
    const across = nearest(grid), down = nearest(grid[0].map((_, c) => grid.map(row => row[c])));
    const edge = [...grid[0], ...grid.map(row => row[m.cols]), ...[...grid[m.rows]].reverse(), ...grid.map(row => row[0]).reverse()];
    if (!insidePolygon(edge, p) && Math.min(across[0], down[0]) > 6) return;      // off the mesh, on what its pin still covers
    const row = down[0] <= across[0];
    if (!handled({rows: m.rows + (row ? 1 : 0), cols: m.cols + (row ? 0 : 1)})) {
      msg.textContent = "One more would make this mesh too dense to work on by hand";
      return;
    }
    const line = row ? "rows" : "cols", asked = {mid, sid, line, at: linesAt(m, line), other: (row ? down : across)[1]};
    adding = asked;
    if (!(await edit([{op: "map_mesh", id: mid, surface: sid, [row ? "add_row" : "add_col"]: [x, y]}])).ok && adding === asked) adding = null;
  }
  // which surface a press is on, for addLine: past its corner pin a mesh can still be the current one's
  function pressOn(e, on, background) {
    if (e.button !== 0 || view !== "to" || drawing) return null;
    const [x, y] = at(e), was = focus === "surface" ? current : null;
    return {sid: on.sid || (background ? current : null), was, x, y, alt: e.altKey, mod: e.shiftKey || e.ctrlKey || e.metaKey, moved: false, count: 1};
  }
  // whether the press let go now adds a row or column: Alt+click, or a double-click. (No dblclick event comes:
  // each press draws the stage anew.) A double-click whose first press picked the surface only picks it
  function addsLine(e) {
    const [a, b] = presses, still = p => !!p && !p.moved && !p.mod && !!p.sid && p.sid === p.was;
    if (e.type !== "pointerup" || e.button !== 0 || !still(b)) return false;
    return b.alt ? !(b.count > 1) : b.count === 2 && still(a) && a.sid === b.sid && !a.alt;
  }
  function removeSurface() {
    if (!current) return;
    sel = new Set([...sel].filter(k => parse(k)[0] !== current));
    edit([{op: "map_remove", id: mid, surface: current}]);
  }
  async function loadFile() {
    if (!files.value || !mid) return;
    const r = await api("/api/mapping", {action: "load", instance: mid, name: files.value});
    msg.textContent = r.ok ? "" : r.error;
  }
  async function saveFile() {
    const name = fileName.value.trim();
    if (!name || !mid) return;
    const r = await api("/api/mapping", {action: "save", instance: mid, name});
    msg.textContent = r.ok ? "" : r.error;
    if (r.ok) { fileName.value = ""; files.dataset.names = ""; }
  }

  // ---- dragging: one gesture, the latest position sent each time the last one is in
  function at(e) {
    const r = frame.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
  }
  function placeOf(k) {                     // a point's place in this view, frame fractions, or null
    const [id, n] = parse(k), s = surface(id);
    if (Array.isArray(n)) return (s && view === "to" && s.mesh && (meshOut(s)[n[0]] || [])[n[1]]) || null;
    const p = pointsOf(id);
    return (p && p[n - 1]) || null;
  }
  // ---- a viewport moved or resized (#974; canvasEdit sends it): in All outputs, and by an edge of the
  // current surface's on the Input view, or with Fit to a surface off by a corner too (with it on, a
  // corner there moves alone: how a slanted viewport is made)
  const canvasPx = px => px * size()[0] / fw;         // on screen, as canvas px
  function edgeAt(e) {                      // {region, part, scene} a press on the Input view takes, or null
    const s = surface(current);
    if (view !== "from" || drawing || !s || locked(s) || paneHidden(s)) return null;
    const [w, h] = size(), px = ([x, y]) => [x * w, y * h], part = boxPart(s.from.map(px), px(at(e)), canvasPx(HANDLE_PX));
    if (!part || !(part[0] || part[1])) return null;
    if (fitted() && ((part[0] && part[1]) || selectMode(e, mouseNav))) return null;
    const region = {mapping: mid, surface: s.id, points: s.from, shape: viewportShape(s, info.size, fitted()), pixels: s.pixels};
    return {region, part, scene: {size: [w, h], regions: otherViewports([key(s.id, 1)])}};
  }
  function takeViewport(e, region, part, from) {
    const [x, y] = at(e);
    canvasEdit.take(region, part, [x, y], from);
    presses = [];
    vdrag = {mapping: region.mapping, surface: region.surface, x0: x, y0: y, x, y, moved: false, count: 1, guides: null, atPress: {}};
    dragKeys(vdrag, e);
    stage.setPointerCapture(e.pointerId);
  }
  function moveViewport() {                 // Shift: the other way about from Lock shape; a move, along one axis
    const got = canvasEdit.move([vdrag.x, vdrag.y], {reach: snapOn && !vdrag.mod ? canvasPx(SNAP_PX) : 0,
                                                     keep: viewportKeeps() !== vdrag.shift, straight: vdrag.shift});
    vdrag.guides = {x: got.x, y: got.y, corner: null, axis: null};
    const s = vdrag.mapping === mid && surface(vdrag.surface);
    if (s) s.from = got.points.map(([, x, y]) => [x, y]);
    if (view === "all") drawAll();
    else { drawFields(); drawOverlay(); }
  }
  function allDown(e) {                     // a press in All outputs: a region (picked, and maybe dragged), or a pan
    const pans = graphDrag(e, false, mouseNav) === "pan";
    if (!pans && e.button !== 0) return;
    stage.focus({preventScroll: true});
    if (!pans) {
      const was = scene, on = canvasPart(was, at(e), canvasPx(HANDLE_PX));
      if (on) {
        pick(on.region.mapping, on.region.surface);         // which draws, and so looks at the scene anew
        takeViewport(e, on.region, on.part, was);
        return;
      }
      if (graphDrag(e, true, mouseNav) !== "pan") return;
    }
    startPan(e, false);
  }
  function hover(e) {                       // the pointer says what a press there would move
    let part = null;
    if (!panning && !e.target.closest(".map-scroll")) {
      const on = view === "all" ? scene && canvasPart(scene, at(e), canvasPx(HANDLE_PX)) : edgeAt(e);
      part = on && on.part;
    }
    const cursor = boxCursor(part);
    stage.classList.toggle("over", !!cursor);
    if (cursor) stage.style.setProperty("--over", cursor);
  }
  // where on an output point p of All outputs' picture (0..1) shows: {id, at: shares of the output}, of the
  // viewport drawn on top there whose output has Edit on, or null (mappointer.js)
  function wallPoint(p) {
    for (const r of scene ? scene.regions.slice().reverse() : []) {
      const inst = insidePolygon(r.points, p) && state.instances.find(i => i.id === r.mapping), m = inst && inst.mapping.mapping;
      if (!m || m.fit === false || !inst.params.some(q => q.id === "edit" && q.value)) continue;
      return {id: inst.id, at: viewportOut({...m.surfaces.find(x => x.id === r.surface), from: r.points}, p)};
    }
    return null;
  }
  function onDown(e) {
    const t = e.target;
    if (!mid || dragging() || panning || !placed) return;
    if (view === "all") { allDown(e); return; }
    const on = t.dataset || {}, edge = e.button === 0 && graphDrag(e, false, mouseNav) !== "pan" ? edgeAt(e) : null;
    const background = !edge && !["key", "sid", "mid", "kcorner", "handle", "camcorner", "camquad"].some(k => on[k]);
    let how = graphDrag(e, background, mouseNav);          // pan or box select, as in the node graph (#955)
    if (drawing && how === "pan" && e.button === 0 && !e.altKey) how = null;    // drawing: a click adds a point
    if (how !== "pan" && e.button !== 0) return;
    stage.focus({preventScroll: true});
    presses = [presses[1], pressOn(e, on, background)];
    if (how === "pan") { startPan(e, background); return; }
    if (edge) {
      sel = new Set();                      // the arrows then move all of it, and a corner still moves alone
      focus = "surface"; picked = true;
      takeViewport(e, edge.region, edge.part, edge.scene);
      draw();
      return;
    }
    if (view === "camera") { camDown(e); return; }
    const [x, y] = at(e);
    if (drawing) {                          // drawing a mask: a click adds a point, the first closes it
      const first = drawing.points[0];
      if (drawing.points.length >= 3 && Math.hypot((x - first[0]) * fw, (y - first[1]) * fh) < 9) finishDrawing();
      else { drawing.points.push([x, y]); drawOverlay(); }
      return;
    }
    let kind = "box";
    if (mapLocked() && t.dataset.handle) return;    // locked: a mask's handle can't move (the keystone can)
    if (t.dataset.kcorner) {                // a keystone corner: the host moves every point after it
      kSel = Number(t.dataset.kcorner);
      picked = false;
      if (keyLocked()) { draw(); return; }  // picked, so the lines say why it stays
      drag = {kind: "keystone", n: kSel, start: kframe[kSel - 1].slice(), x0: x, y0: y, x, y, moved: false, ...dragStart(e)};
      stage.setPointerCapture(e.pointerId);
      drawOverlay();
      return;
    }
    kSel = null;
    if (t.dataset.handle) {                 // a bezier handle of the current mask
      const [m, n, which] = t.dataset.handle.split("/"), hs = mask(m) && mask(m).handles, h = hs && hs[Number(n) - 1];
      if (!h) return;
      picked = true;
      drag = {kind: "ctl", mask: m, n: Number(n), which, start: h[which === "in" ? 0 : 1].slice(), x0: x, y0: y, x, y,
              moved: false, ...dragStart(e)};
      stage.setPointerCapture(e.pointerId);
      return;
    }
    // Shift-click adds a point or surface, or takes it out: the modifiers Mouse navigation's
    // Selection modifiers say (#455: selectMode), as in the node graph
    const pick = mappingPick(selectMode(e, mouseNav), sel, t.dataset.key ? [t.dataset.key] : null);
    if (t.dataset.key) {
      const k = t.dataset.key, id = parse(k)[0];
      if (mask(id)) { curMask = id; focus = "mask"; } else { current = id; focus = "surface"; lastMesh = k; }
      [sel, kind] = pick;
    } else if (t.dataset.sid || t.dataset.mid) {
      const m = t.dataset.mid && mask(t.dataset.mid);
      const ks = m ? maskKeys(m) : [1, 2, 3, 4].map(n => key(t.dataset.sid, n));
      if (m) { curMask = m.id; focus = "mask"; } else { current = t.dataset.sid; focus = "surface"; }
      [sel, kind] = mappingPick(selectMode(e, mouseNav), sel, ks, true);
    } else [sel] = pick;
    if (t.dataset.key || t.dataset.sid || t.dataset.mid) picked = true;
    prune();                                // a locked surface's points don't ride along
    const from = {}, stuck = kind === "points" && [...sel].some(held);    // welded to a locked one
    if (stuck) msg.textContent = "Welded to a locked surface: nothing moves";
    for (const k of sel) {
      const p = placeOf(k);
      if (p) from[k] = p.slice();
    }
    if (kind === "points" && (stuck || !Object.keys(from).length)) kind = "none";   // send nothing
    drag = {kind, from, x0: x, y0: y, x, y, moved: false, kept: new Set(sel), ...dragStart(e)};
    stage.setPointerCapture(e.pointerId);
    draw();
  }
  function onMove(e) {
    if (panning) {
      const dx = e.clientX - panning.x, dy = e.clientY - panning.y, {s, x, y} = panning.from;
      if (!panning.moved && Math.hypot(dx, dy) < 3) return;
      panning.moved = true;
      if (presses[1]) presses[1].moved = true;
      stage.classList.add("panning");
      moveView({s, x: x + unzoom(dx), y: y + unzoom(dy)});
      return;
    }
    if (view === "camera") { camMove(e); return; }
    if (vdrag) {
      dragKeys(vdrag, e);
      [vdrag.x, vdrag.y] = at(e);
      if (!vdrag.moved && Math.hypot((vdrag.x - vdrag.x0) * fw, (vdrag.y - vdrag.y0) * fh) < 3) return;
      vdrag.moved = true;
      moveViewport();
      return;
    }
    if (!drag) hover(e);
    if (drawing) { drawing.hover = at(e); drawOverlay(); return; }
    if (!drag) return;
    dragKeys(drag, e);
    [drag.x, drag.y] = at(e);
    if (!drag.moved && Math.hypot((drag.x - drag.x0) * fw, (drag.y - drag.y0) * fh) < 3) return;
    drag.moved = true;
    if (presses[1]) presses[1].moved = true;
    applyDrag();
  }
  // ---- the drag's keys (#960): one held at the press is the selection's (mappingPick), so it counts
  // only once it has been seen let go; pressed after that, Shift keeps the drag to one axis and Ctrl
  // or Cmd stops it snapping
  const dragStart = e => ({atPress: {shift: e.shiftKey, mod: e.ctrlKey || e.metaKey}, shift: false, mod: false});
  function dragKeys(d, e) {
    const down = {shift: e.shiftKey, mod: e.ctrlKey || e.metaKey};
    for (const k in down) {
      if (!down[k]) d.atPress[k] = false;
      d[k] = down[k] && !d.atPress[k];
    }
  }
  // how far a drag (or a camera corner's) has gone, frame fractions, and the axis Shift holds it to:
  // the one it has gone further along on screen: [dx, dy, "x" | "y" | null]
  function travel(d) {
    const dx = d.x - d.x0, dy = d.y - d.y0;
    const axis = !d.shift ? null : Math.abs(dx * fw) >= Math.abs(dy * fh) ? "x" : "y";
    return [axis === "y" ? 0 : dx, axis === "x" ? 0 : dy, axis];
  }
  // Pressing a key acts at once, letting one go at the next move: so letting go of the key with the
  // button keeps what shows
  for (const type of ["keydown", "keyup"]) document.addEventListener(type, e => {
    const d = drag || camDrag || vdrag;
    if (!d || e.repeat || !["Shift", "Control", "Meta"].includes(e.key)) return;
    dragKeys(d, e);
    if (type !== "keydown") return;
    if (camDrag) camApply();
    else if (vdrag) { if (vdrag.moved) moveViewport(); }
    else if (drag.moved) applyDrag();
  });
  // every corner a dragged one may land on, as the host's map_points has it: none in Input
  function snapTargets(corners) {
    if (view !== "to") return [];
    const own = new Set(corners), moving = new Set(corners.map(k => parse(k)[0])), out = [];
    for (const k of corners) for (const [o, n] of welded(...parse(k))) own.add(key(o, n));
    for (const o of surfaces()) {
      if (!moving.has(o.id) && !paneHidden(o)) o.to.forEach((p, i) => { if (!own.has(key(o.id, i + 1))) out.push(p); });
    }
    return out;
  }
  // the viewports of the picture the surfaces of `corners` take, but their own and those the pane hides
  function otherViewports(corners) {
    const moving = new Set(corners.map(k => parse(k)[0])), first = surface([...moving][0]);
    const wire = first && ((state.graph && state.graph.wires) || []).find(w => w.to[0] === mid && w.to[1] === `picture${first.input}`);
    if (!wire) return [];
    // canvasScene keeps to another picture when no switched-on surface takes the one asked for
    const scene = canvasScene(state, mid, null, wire.from[0]);
    return scene.picture !== wire.from[0] ? [] : scene.regions.filter(r => r.mapping !== mid
      || (!moving.has(r.surface) && surface(r.surface) && !paneHidden(surface(r.surface))));
  }
  // The dragged points (drag.from) moved and snapped. The whole selection takes one snap, so that it
  // keeps its shape: [where they show, where they are sent, what the host is to snap them with]. One
  // surface's corners alone are sent as dragged, for the host to snap; anything more, already snapped
  function movePoints() {
    const [dx, dy, axis] = travel(drag), moves = {};
    for (const [k, [px, py]] of Object.entries(drag.from)) moves[k] = [px + dx, py + dy];
    const corners = Object.keys(moves).filter(k => { const [id, n] = parse(k); return surface(id) && !Array.isArray(n); });
    const radii = snapOn && !drag.mod && corners.length ? [SNAP_PX / fw, SNAP_PX / fh] : null;
    // in Input a viewport's edges land on other viewports' too (#972). The host's snap knows the
    // picture's edges and centre alone, so with others about, what is snapped here is sent
    const others = radii && view === "from" ? otherViewports(corners) : [];
    const lines = others.length ? boxLines(others.map(r => r.points), [1, 1]).map(l => l.concat(CFG.mapping.snap_lines)) : CFG.mapping.snap_lines;
    drag.guides = radii && mapSnap(corners.map(k => moves[k]), snapTargets(corners), radii, lines, axis);
    if (!drag.guides) return [moves, moves, {}];
    const shown = {};
    for (const [k, [x, y]] of Object.entries(moves)) shown[k] = [x + drag.guides.dx, y + drag.guides.dy];
    corners.forEach((k, i) => { shown[k] = drag.guides.points[i]; });
    const one = !others.length && corners.length === Object.keys(moves).length && new Set(corners.map(k => parse(k)[0])).size === 1;
    return one ? [shown, moves, {snap: radii, ...(axis ? {snap_axis: axis} : {})}] : [shown, shown, {}];
  }
  function applyDrag() {                    // what the drag has done so far, shown here and sent
    const [dx, dy] = travel(drag);
    if (drag.kind === "keystone") {
      const p = [drag.start[0] + dx, drag.start[1] + dy];
      kframe[drag.n - 1] = p;
      pending = [{op: "map_keystone", id: mid, points: [[drag.n, ...p]]}];
      pump();
    } else if (drag.kind === "ctl") {
      const m = mask(drag.mask), h = m && m.handles && m.handles[drag.n - 1];
      if (!h) return;
      const p = [drag.start[0] + dx, drag.start[1] + dy];
      h[drag.which === "in" ? 0 : 1] = p;
      pending = [{op: "map_points", id: mid, mask: m.id, which: drag.which, points: [[drag.n, ...p]]}];
      pump();
    } else if (drag.kind === "points") {
      const [shown, sent, hostSnap] = movePoints(), by = {}, meshBy = {}, byMask = {};
      for (const k in drag.from) {
        const [id, n] = parse(k), s = surface(id), m = s ? null : mask(id), to = shown[k];
        if (s && Array.isArray(n)) {
          override[k] = to;
          (meshBy[id] = meshBy[id] || []).push([...n, ...sent[k]]);
        } else if (s) {                     // as the host will: welded corners carried
          (by[id] = by[id] || []).push([n, ...sent[k]]);
          s[view][n - 1] = to;
          if (view === "to") for (const [o, w] of welded(id, n)) if (surface(o)) surface(o).to[w - 1] = to;
        } else if (m) {                     // its handles go with it, as the host moves them
          const [ox, oy] = m.points[n - 1], h = m.handles && m.handles[n - 1];
          if (h) m.handles[n - 1] = h.map(([hx, hy]) => [hx + to[0] - ox, hy + to[1] - oy]);
          m.points[n - 1] = to;
          (byMask[id] = byMask[id] || []).push([n, ...sent[k]]);
        }
      }
      pending = Object.entries(by).map(([sid, points]) => ({op: "map_points", id: mid, surface: sid, which: view, points, ...hostSnap}))
        .concat(Object.entries(meshBy).map(([sid, points]) => ({op: "map_points", id: mid, surface: sid, which: "mesh", points})))
        .concat(Object.entries(byMask).map(([m, points]) => ({op: "map_points", id: mid, mask: m, points})));
      pump();
    } else if (drag.kind === "box") {
      const [x0, x1] = [drag.x0, drag.x].sort((a, b) => a - b), [y0, y1] = [drag.y0, drag.y].sort((a, b) => a - b);
      sel = new Set(drag.kept);
      const inside = ([px, py]) => px >= x0 && px <= x1 && py >= y0 && py <= y1;
      for (const s of visible()) {
        s[view].forEach((p, i) => { if (inside(p)) sel.add(key(s.id, i + 1)); });
        const grid = view === "to" && s.id === current ? meshOut(s) : null;
        if (grid) grid.forEach((row, r) => row.forEach((p, c) => { if (!cornerOf(s.mesh, r, c) && inside(p)) sel.add(mkey(s.id, r, c)); }));
      }
      if (view === "to") for (const m of masks()) m.points.forEach((p, i) => { if (inside(p)) sel.add(key(m.id, i + 1)); });
    }
    drawOverlay();
  }
  function onUp(e) {
    if (vdrag) {
      const {mapping, surface: sid, count, moved} = vdrag;
      vdrag = null;
      canvasEdit.up();
      if (view === "all" && count === 2 && !moved && e.type === "pointerup") open(mapping, sid);
      else draw();
      return;
    }
    const adds = addsLine(e);
    if (panning) {
      const clears = panning.clears && !panning.moved && e.type === "pointerup";
      panning = null;
      stage.classList.remove("panning");
      if (clears) { sel = new Set(); kSel = null; picked = false; draw(); }
      if (adds) addLine(presses[1]);
      return;
    }
    if (view === "camera") { camUp(); return; }
    if (!drag) return;
    if (drag.kind === "box") picked = sel.size > 0;       // a press on the empty stage: the projector's settings
    drag = null;
    if (gesture && !inflight && !pending) endGesture();     // else the last send ends it
    draw();
    if (adds) addLine(presses[1]);
  }
  async function pump() {
    if (drag && gesture) steps = [];        // another drag before the last had landed: one step of Undo with it
    if (inflight || !pending) return;
    const edits = pending, id = mid;
    pending = null; inflight = true;
    const start = gesture ? [] : [{op: "map_gesture", id, gesture: "start"}];
    gesture = id;
    try { await edit(start.concat(edits)); } catch (err) { /* the app is stopping */ }
    inflight = false;
    if (pending) pump();
    else if (!drag && gesture) endGesture();
  }
  async function endGesture() {
    const id = gesture;
    gesture = null; inflight = true;        // the next drag's first send waits for all of this
    try {
      await edit([{op: "map_gesture", id, gesture: "end"}]);
      while (steps.length) await stepBack(steps.shift());
    } catch (err) { /* the app is stopping */ }
    inflight = false;
    if (pending) pump();
  }
  // Undo and Redo: nothing mid-drag (the drag's next move would undo it); pressed as a drag is let go,
  // before all of it has reached the host, they wait for it, or they would undo what came before it.
  // One list of steps for every output (outputs_undo.py), so it can be one that isn't open: that is said
  function undoRedo(op) {
    if (dragging()) return;
    if (gesture || inflight || pending) steps.push(op);
    else canvasEdit.after(() => stepBack(op));
  }
  async function stepBack(op) {
    const open = view === "all" ? null : mid, r = await edit([{op}]);
    if (!r.ok || !r.stepped) return;
    const {ids, passed} = r.stepped, word = op === "outputs_undo" ? "Undone" : "Done again";
    const other = open && ids.length && !ids.includes(open) ? `${word} on ${ids.map(id => (state.instances.find(i => i.id === id) || {name: id}).name).join(", ")}` : "";
    msg.textContent = passed ? `${passed} stays: the node graph has changed since. ${op === "outputs_undo" ? "Undo" : "Redo"} it there` : other;
    if (r.added && r.added.length) await mappingList.select(r.added[0], null, false);     // an output brought back
  }

  // ---- keys, while the view has the focus
  function pickPoint(k) {                   // this point alone, in view
    const id = parse(k)[0];
    sel = new Set([k]);
    kSel = null;
    picked = true;
    if (mask(id)) { curMask = id; focus = "mask"; } else { current = id; focus = "surface"; lastMesh = k; }
    draw();
    reveal([k]);
  }
  function stepPoint(d) {                   // Tab: each surface's corners, then its mesh's other points; the masks'
    const inner = s => (view === "to" && s.mesh && handled(s.mesh)
      ? s.mesh.points.map((_, i) => [Math.floor(i / (s.mesh.cols + 1)), i % (s.mesh.cols + 1)])
        .filter(([r, c]) => !cornerOf(s.mesh, r, c)).map(([r, c]) => mkey(s.id, r, c)) : []);
    const all = visible().flatMap(s => [1, 2, 3, 4].map(n => key(s.id, n)).concat(inner(s)))
      .concat(view === "to" ? masks().flatMap(maskKeys) : []).filter(k => !held(k));
    if (!all.length) return;
    const place = new Map(all.map((k, i) => [k, i])), at = [...sel].map(k => (place.has(k) ? place.get(k) : -1));
    pickPoint(all[((at.length ? Math.max(...at) : d > 0 ? -1 : 0) + d + all.length) % all.length]);
  }
  // Ctrl or Cmd+arrows: of the points next to the one picked (along its mesh's rows and columns, its
  // surface's edges or its mask's outline), the one that way on the screen; none that way: it stays
  function pickBeside([dx, dy]) {
    const from = sel.has(lastMesh) ? lastMesh : [...sel].pop();
    if (!from) { stepPoint(1); return; }
    const [id, n] = parse(from), s = surface(id), here = placeOf(from);
    if (!here) return;
    let next;
    if (s) {
      const m = view === "to" && s.mesh && handled(s.mesh) ? s.mesh : {rows: 1, cols: 1}, [r, c] = gridOf(m, n);
      next = [[r - 1, c], [r + 1, c], [r, c - 1], [r, c + 1]].filter(([a, b]) => a >= 0 && b >= 0 && a <= m.rows && b <= m.cols)
        .map(([a, b]) => pointKey(id, m, a, b));
    } else {
      const count = mask(id).points.length;
      next = [n % count + 1, (n + count - 2) % count + 1].map(i => key(id, i));
    }
    const that = next.filter(k => !held(k)).map(k => {        // how much of the way to it is that way
      const p = placeOf(k), x = (p[0] - here[0]) * fw, y = (p[1] - here[1]) * fh;
      return [(x * dx + y * dy) / (Math.hypot(x, y) || Infinity), k];
    }).filter(([share]) => share > 0.5).sort((a, b) => b[0] - a[0])[0];
    if (that) pickPoint(that[1]);
  }
  function selectLine(row) {               // R / C: the row or column of the mesh point (or corner) last picked
    const [sid, n] = lastMesh ? parse(lastMesh) : [current, null], s = surface(sid), m = s && s.mesh;
    if (!m || view !== "to" || flat() || n === null) return;
    const ks = lineKeys(s, row, gridOf(m, n)[row ? 0 : 1]);
    sel = new Set(ks);
    current = sid;
    picked = true;
    draw();
    reveal(ks);
  }
  function onKey(e) {                     // the Fixed keys while drawing a mask; the rest are keyBindings'
    if (!drawing) return;
    const k = e.key;
    if (k === "Enter") finishDrawing();
    else if (k === "Escape") { drawing = null; draw(); }
    else if (k === "Backspace") { drawing.points.pop(); drawOverlay(); }
    else return;
    e.preventDefault();
    e.stopPropagation();
  }
  // Its keys (keys.py's Outputs scope, #453), while the focus is inside the stage: in the Camera
  // view only undo and redo, and none while drawing a mask (those are onKey's); in All outputs those
  // that say so. Not taken (false), a key goes on to the Global scope and the page.
  const onStage = e => !!e.target.closest(".map-stage");
  const mapKey = (fn, all) => e => {        // a stage's key; declined elsewhere, so it goes on to the next Scope
    if (!onStage(e) || !mid || drawing || view === "camera" || (view === "all" && !all)) return false;
    return fn(e) === false ? false : undefined;
  };
  const paneKey = fn => () => { if (!mid || drawing) return false; fn(); };   // the whole pane's
  function nudge([dx, dy], step) {          // the picked keystone corner, else the selected points; in All outputs,
    if (view === "all") return dragging() ? undefined : canvasEdit.nudge(scene && scene.regions.find(r => r.current), [dx, dy], step);    // the viewport
    if (keyOn && kSel && view === "to") {
      if (keyLocked()) return;
      const [w, h] = info.size, [x, y] = kframe[kSel - 1];
      kframe[kSel - 1] = [x + dx * step / w, y + dy * step / h];
      edit([{op: "map_keystone", id: mid, points: [[kSel, x + dx * step / w, y + dy * step / h]]}]);
    } else transform({move: [dx * step, dy * step]});
  }
  // the pane: Duplicate and Undo anywhere in it, the rest on its stage, whichever one holds the focus
  keyBindings.pane("mapping", {contains: t => !!(t && t.closest && t.closest("#mapping"))});
  keyBindings.on("map_undo", () => { if (drawing) return false; undoRedo("outputs_undo"); });
  keyBindings.on("map_redo", () => { if (drawing) return false; undoRedo("outputs_redo"); });
  keyBindings.on("map_duplicate", duplicate, {inFields: true});    // always taken: never the bookmark
  for (const [way, d] of Object.entries({left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]})) {
    for (const [size, step] of [["", "step"], ["_more", "shift"], ["_less", "alt"]]) {
      keyBindings.on(`map_nudge_${way}${size}`, mapKey(() => nudge(d, CFG.mapping.nudge[step]), true));
    }
    keyBindings.on(`map_beside_${way}`, mapKey(() => pickBeside(d)));
  }
  keyBindings.on("map_next_point", mapKey(() => stepPoint(1)));
  keyBindings.on("map_previous_point", mapKey(() => stepPoint(-1)));
  keyBindings.on("map_row", mapKey(() => selectLine(true)));
  keyBindings.on("map_column", mapKey(() => selectLine(false)));
  // taken whenever it isn't drawing's Backspace, so it never deletes the node graph's boxes
  keyBindings.on("map_remove", e => {
    if (drawing || !onStage(e)) return false;
    if (view === "all") msg.textContent = "Open an output (double-click it) to delete a surface or mask of it";
    else if (mid && view !== "camera") removeCurrent();
  });
  keyBindings.on("map_edit", mapKey(() => { if (fitted()) flip("edit"); }, true));
  keyBindings.on("map_test_card", mapKey(() => { flip("test_card"); }, true));
  // the view's (#955): in every view, and while drawing a mask. Taken during a drag too, where they
  // do nothing, so that Ctrl+- never zooms the page and moves the stage under the pointer
  const viewAction = fn => e => { if (!mid || !onStage(e)) return false; fn(); };
  keyBindings.on("map_fit", viewAction(fitView));
  keyBindings.on("map_zoom_in", viewAction(() => zoomBy(1.25)));
  keyBindings.on("map_zoom_out", viewAction(() => zoomBy(1 / 1.25)));
  addEventListener("resize", () => draw());
  // what a check can read: the Mapping shown, its view, the selection and the surfaces drawn
  window.mappingReport = () => ({mapping: mid, view, current, selected: [...sel], snap: snapOn, hidden: hiddenIn(mid), full, picked, both: !!other,
                                 picture: view === "all" && scene ? scene.picture : null,
                                 regions: svg ? svg.querySelectorAll("polygon.region").length : 0,
                                 live: (live && live.drawn) || null, live_other: (other && other.live.drawn) || null,
                                 point: pointFields ? {what: pointFields.what.textContent, x: pointFields.x.value, y: pointFields.y.value} : null,
                                 surfaces: svg ? svg.querySelectorAll("polygon.surf").length : 0,
                                 mesh_handles: svg ? svg.querySelectorAll("circle.mhandle").length : 0,
                                 welds: svg ? svg.querySelectorAll("circle.weld").length : 0,
                                 soft_zones: svg ? svg.querySelectorAll("polygon.soft").length : 0,
                                 mask: curMask, masks: svg ? svg.querySelectorAll("path.maskshape").length : 0,
                                 blend: blendPlan, blend_parts: blendView ? blendView.querySelectorAll("rect.part").length : 0,
                                 drawing: drawing ? drawing.points.length : null,
                                 keystone: keyOn ? kframe : null, keystone_handles: svg ? svg.querySelectorAll("rect.khandle").length : 0});
  return {update, setFull, open, out: () => setView("all"), wallPoint, get full() { return full; }};
})();
