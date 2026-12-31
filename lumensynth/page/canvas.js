// ---------------------------------------------------------------- the picked output (#463)
// The patch's Viewport Outs (Mappings in the code: docs/adr/0019), their colours and which one is
// picked: one component (docs/adr/0011), so the Outputs window's list and stage and, later, a venue
// view (#290) show the same ones with the same pick. The pick is the shared selection a node-graph
// click sets (POST /api/select: state's "selection"): the one selected last anywhere, else the one
// picked before, else the patch's first. select() picks one (and its surface, map_select, sent first
// so every page finds it picked when it follows): front true brings its panes' tabs forward as a
// node-graph click does; false (a click in the Outputs window) leaves every tab as it is.
// Each row's controls (#465; projectors.js draws them): setColour (a palette colour: the colour edit,
// a node-graph undo step), lock (the lock edit, saved and undoable too), flip (its own edit or
// test_card parameter, as the window's buttons set them), and solo and hide, the page's view state:
// kept here only, so not saved, not undoable and gone after a reload. drawn() is what they leave in
// All outputs: the solo one alone, else every one not hidden.
// an edit made in the Outputs window: among the steps its Undo takes back, whichever output it is on
// (outputs_undo.py, #977)
const outputsEdit = edits => api("/api/edit", {edits, outputs: true});

const mappingList = (() => {
  let picked = null, seen = null;           // the Mapping picked; the selection (n) last followed
  let soloed = null;                        // the Mapping shown alone, or null
  const hidden = new Set();                 // the Mappings not drawn
  const COLOUR = /^#[0-9a-fA-F]{6}$/;
  const all = s => (s.instances || []).filter(i => i.mapping);
  const colour = inst => (COLOUR.test(inst.mapping.colour || "") ? inst.mapping.colour : "#888888");
  const on = (inst, pid) => { const p = inst.params.find(p => p.id === pid); return !!(p && p.value); };
  function drawn(s) {                       // the ids of the Mappings drawn, in patch order
    const ids = all(s).map(i => i.id);
    if (!ids.includes(soloed)) soloed = null;       // a Mapping removed: forgotten, so a new one
    for (const id of [...hidden]) if (!ids.includes(id)) hidden.delete(id);   // given its id isn't hidden
    return soloed ? [soloed] : ids.filter(id => !hidden.has(id));
  }
  const solo = id => { soloed = soloed === id ? null : id; };
  const hide = id => { if (!hidden.delete(id)) hidden.add(id); };
  const setColour = (id, c) => outputsEdit([{op: "color", id, color: c}]);
  const lock = (id, locked) => outputsEdit([{op: "lock", id, locked: !!locked}]);
  const flipped = {};                      // "id/pid" -> {value, at}: the value sent last
  function flip(s, id, pid) {               // a toggle parameter of Mapping id: on if off, else off
    const inst = all(s).find(i => i.id === id), key = `${id}/${pid}`;
    if (!inst) return Promise.resolve();
    const last = flipped[key], was = last && last.at > Date.now() - 1000 ? last.value : on(inst, pid);
    flipped[key] = {value: !was, at: Date.now()};   // a second press before the state comes flips it back
    return api("/api/control", {address: CFG.control.param.replace("{instance}", id).replace("{param}", pid),
                                args: [was ? 0 : 1]});
  }
  function follow(s) {                      // the Mapping picked now (null: the patch has none)
    const ids = all(s).map(i => i.id), pick = s.selection;
    if (pick && pick.n !== seen) {
      seen = pick.n;
      if (ids.includes(pick.instance)) picked = pick.instance;
    }
    if (!ids.includes(picked)) picked = ids.length ? ids[0] : null;
    return picked;
  }
  // with Fit to a surface off (#973), a Mapping's first surface alone is drawn
  const shownSurfaces = i => (i.mapping.mapping.fit === false ? i.mapping.mapping.surfaces.slice(0, 1) : i.mapping.mapping.surfaces);
  // a row per Mapping, in patch order: {id, name, colour, size (its output's, as text), selected,
  // solo, hidden, locked, fitted (Fit to a surface, #973), inputs, edit, test_card, blackout}
  const rows = s => {
    const now = follow(s);
    return all(s).map(i => ({id: i.id, name: i.name, colour: colour(i), size: i.mapping.size.join(" × "), selected: i.id === now,
                             solo: i.id === soloed, hidden: hidden.has(i.id), locked: !!i.mapping.locked,
                             fitted: i.mapping.mapping.fit !== false,
                             inputs: [...new Set(shownSurfaces(i).map(x => x.input))],     // the picture<n> it shows, the first surface's first
                             edit: on(i, "edit"), test_card: on(i, "test_card"), blackout: on(i, "blackout")}));
  };
  async function select(id, surface, front) {
    picked = id;
    if (surface) await api("/api/edit", {edits: [{op: "map_select", id, surface, points: []}]});
    await selectBox({instance: id, show: !!front});
  }
  const keep = id => { picked = id; };      // a pane that can't follow the pick now (mid-drag) keeps its own
  return {follow, rows, select, keep, colour, drawn, solo, hide, setColour, lock, flip};
})();

// What an output can be fed: Video Out's picture first, then each box that makes a picture and each
// Group's picture output, as the node graph shows them: [{value, from: [id, port], label, video}]. now:
// the [id, port] wired in, or null; it is listed too where it is none of those (a box inside a Group)
function outputPictures(s, now = null) {
  const {instances = [], wires = [], groups = []} = s.graph || {}, out = [];
  const grouped = new Set(groups.flatMap(g => g.members));
  const add = (from, label, video) => out.push({value: JSON.stringify(from), from, label, video: !!video});
  for (const b of instances)
    if (b.module === "video_out" && wires.some(w => w.to[0] === b.id && w.to[1] === "picture")) add([b.id, "picture"], `${b.name}'s picture`, true);
  for (const b of instances) {
    const port = !grouped.has(b.id) && b.category !== "Outputs" && b.outputs.find(p => p.kind === "picture");
    if (port) add([b.id, port.id], b.name);
  }
  for (const g of groups) {
    const made = g.outputs.filter(p => p.kind === "picture");
    for (const p of made) add(p.port, made.length > 1 ? `${g.name}, ${p.name}` : g.name);
  }
  if (now && !out.some(o => o.from[0] === now[0] && o.from[1] === now[1])) {
    const from = groups.find(g => g.members.includes(now[0])) || instances.find(b => b.id === now[0]);
    add([now[0], now[1]], from ? from.name : now[0]);
  }
  return out;
}

// All outputs' picture and regions (#463): the input picture picked (#467: the instance id
// `pick`, the page's own view state), else, as when the pick is no longer wired into any Mapping,
// the one most of the patch's surfaces take (the instance wired into their Mapping's picture<n>;
// on a tie the first found, patch order; none wired: the surfaces taking nothing)
// and, over it, every visible surface's input region ("from") of every Mapping that takes that
// picture: {picture: instance id or null, size: the canvas [w, h] px, regions: [{mapping,
// surface, points: [[x, y] 0..1, ...], colour, label, selected, current, locked, shape
// (viewportShape's)}], hidden: [the Mappings left out, sorted], pictures: [{id, name, surfaces: how many take it}, every instance wired into
// a Mapping's picture<n>, patch order], takes: {Mapping id: "takes Bus 2" for a Mapping with
// surfaces on another (wired) picture, "also takes Bus 2" when some are on this one}}, drawn in that order
// (the selected Mapping's last, on top, and of those the current one: `surface`, else the one picked
// in the host's state, else its first). shown: the ids of the Mappings drawn (mappingList.drawn:
// solo and hide, #465), null for all. A region is a polygon of any number of points (#290, "Ready
// for 3D"), and canvasHit tests it as one.
function canvasScene(s, selected, shown = null, pick = null, surface = null) {
  const wires = (s.graph && s.graph.wires) || [];
  const source = (mid, n) => { const w = wires.find(w => w.to[0] === mid && w.to[1] === `picture${n}`); return w ? w.from[0] : null; };
  const visible = (inst, x) => { const p = inst.params.find(p => p.id === `${x.id}_visible`); return !p || !!p.value; };
  const instances = s.instances || [], mappings = instances.filter(i => i.mapping);
  const drawn = mappings.filter(i => !shown || shown.includes(i.id));
  const all = [];
  for (const inst of mappings)       // with Fit to a surface off (#973), its first surface alone is drawn
    for (const x of inst.mapping.mapping.fit === false ? inst.mapping.mapping.surfaces.slice(0, 1) : inst.mapping.mapping.surfaces)
      if (visible(inst, x)) all.push({inst, x, from: source(inst.id, x.input), drawn: drawn.includes(inst)});
  const counts = new Map(), any = all.some(r => r.drawn);   // the default: the drawn Mappings' (none drawn: all of them)
  for (const r of all) if (r.from && (r.drawn || !any)) counts.set(r.from, (counts.get(r.from) || 0) + 1);
  let picture = null, most = 0;
  for (const [src, n] of counts) if (n > most) { picture = src; most = n; }
  const wired = new Set(all.map(r => r.from));             // by a visible surface: a picture none shows draws nothing
  const pictures = instances.filter(i => wired.has(i.id))
    .map(i => ({id: i.id, name: i.name, surfaces: all.filter(r => r.from === i.id).length}));
  if (pick !== null && pictures.some(p => p.id === pick)) picture = pick;
  const named = id => (instances.find(i => i.id === id) || {name: id}).name;
  const takes = {};
  for (const inst of mappings) {
    const mine = all.filter(r => r.inst === inst), others = [...new Set(mine.map(r => r.from))].filter(f => f && f !== picture);
    if (others.length) takes[inst.id] = (mine.some(r => r.from === picture) ? "also takes " : "takes ") + others.map(named).join(", ");
  }
  const regions = all.filter(r => r.drawn && r.from === picture).map(({inst, x}) => ({
    mapping: inst.id, surface: x.id, points: x.from.map(p => p.slice()), colour: mappingList.colour(inst),
    label: `${inst.name} / ${x.name || x.id}`, selected: inst.id === selected, locked: !!(inst.mapping.locked || x.locked),
    current: inst.id === selected && x.id === (surface || inst.mapping.selected || inst.mapping.mapping.surfaces[0].id),
    shape: viewportShape(x, inst.mapping.size, inst.mapping.mapping.fit !== false),
    ...(x.pixels ? {pixels: x.pixels.slice()} : {})}));
  const height = r => (r.current ? 2 : r.selected ? 1 : 0);
  return {picture, size: s.canvas, regions: regions.sort((a, b) => height(a) - height(b)),
          hidden: mappings.filter(i => !drawn.includes(i)).map(i => i.id).sort(), pictures, takes};
}
// The picture menu over All outputs (#467): an option per picture wired into a Mapping, by
// name, the scene's picked; hidden when there is nothing else to pick. Showing none (the Mappings
// drawn take nothing): a "No picture" option first, picked but not pickable, so each wired one is.
function canvasPicker(scene) {
  const options = scene.pictures.map(p => ({value: p.id, label: p.name, selected: p.id === scene.picture, disabled: false}));
  if (!options.some(o => o.selected)) options.unshift({value: "", label: "No picture", selected: true, disabled: true});
  return {hidden: options.length < 2, options};
}
// the region at a point of the picture (0..1) that can be picked: the one drawn on top there not
// of a locked Mapping (#465), or null
function canvasHit(scene, p) {
  for (let i = scene.regions.length - 1; i >= 0; i--)
    if (!scene.regions[i].locked && insidePolygon(scene.regions[i].points, p)) return scene.regions[i];
  return null;
}
// the regions as SVG markup for a picture drawn w x h px: each polygon outlined in its Mapping
// colour (a locked one's dashed, its label after a lock), its label at its middle, or lines
// below that where it would cover a label before it. The current one has square handles on its
// corners and edges, to resize it by (#974): not a locked one
function canvasSvg(scene, w, h) {
  const line = 14, wide = t => t.length * 6.5, placed = [];      // a label's height and (about) width, px
  const esc = t => String(t).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]);
  const num = v => String(Math.round(v * 10) / 10);
  return scene.regions.map(r => {
    const label = (r.locked ? "🔒 " : "") + r.label;
    const pts = r.points.map(([x, y]) => [x * w, y * h]);
    const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length;
    let cy = pts.reduce((a, p) => a + p[1], 0) / pts.length;
    const covers = q => Math.abs(q.x - cx) < (q.w + wide(label)) / 2 && Math.abs(q.y - cy) < line;
    while (placed.some(covers)) cy += line;
    placed.push({x: cx, y: cy, w: wide(label)});
    const ids = `data-mapping="${esc(r.mapping)}" data-surface="${esc(r.surface)}"`;
    const cls = (r.locked ? " locked" : "") + (r.selected ? " selected" : "");
    const tip = r.locked ? `${r.label} (locked: unlock it in the list to pick it here)` : r.label;
    const square = ([x, y], on) => `<rect class="vhandle" ${ids} ${on} x="${num(x - 4)}" y="${num(y - 4)}" width="8" height="8" `
      + `stroke="${r.colour}"></rect>`;
    const between = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
    const handles = !r.current || r.locked ? "" : pts.map((p, i) => square(between(p, pts[(i + 1) % pts.length]), `data-edge="${i + 1}"`))
      .concat(pts.map((p, i) => square(p, `data-corner="${i + 1}"`))).join("");
    return `<polygon class="region${cls}" ${ids} points="${pts.map(p => p.map(num).join(",")).join(" ")}" `
      + `stroke="${r.colour}" fill="${r.colour}"><title>${esc(tip)}</title></polygon>`
      + `<text class="label${r.selected ? " selected" : ""}" x="${num(cx)}" y="${num(cy)}" fill="${r.colour}">${esc(label)}</text>`
      + handles;
  }).join("");
}
// What a press at a point of the picture (0..1) takes: {region, part: boxPart's}, an edge or a corner
// of the current region first, within `reach` canvas px, else the region on top there, so that an edge
// under it isn't taken from it; none of a locked one's (#466). Or null
function canvasPart(scene, p, reach) {
  const px = q => [q[0] * scene.size[0], q[1] * scene.size[1]], part = r => boxPart(r.points.map(px), px(p), reach);
  const mine = scene.regions.find(r => r.current && !r.locked), of = mine && part(mine);
  if (of && (of[0] || of[1])) return {region: mine, part: of};
  const region = canvasHit(scene, p);
  return region && {region, part: part(region)};
}
// The map of the unit square (corners top left, then clockwise) onto the quad q, and back again: the
// perspective one a corner pin draws with (mesh.py's pin)
function quadMap(q) {                       // (u, v) -> [x, y]
  const [a, b, c, d, e, f, g, h] = quadTerms(q);
  return (u, v) => { const w = g * u + h * v + 1; return [(a * u + b * v + c) / w, (d * u + e * v + f) / w]; };
}
function quadUnit(q) {                      // (x, y) -> [u, v]
  const [a, b, c, d, e, f, g, h] = quadTerms(q);
  return (x, y) => {
    const w = (d * h - e * g) * x + (b * g - a * h) * y + a * e - b * d;
    return [((e - f * h) * x + (c * h - b) * y + b * f - c * e) / w, ((f * g - d) * x + (a - c * g) * y + c * d - a * f) / w];
  };
}
function quadTerms([[x0, y0], [x1, y1], [x2, y2], [x3, y3]]) {
  const dx1 = x1 - x2, dx2 = x3 - x2, dx3 = x0 - x1 + x2 - x3, dy1 = y1 - y2, dy2 = y3 - y2, dy3 = y0 - y1 + y2 - y3;
  const det = dx1 * dy2 - dx2 * dy1;
  const g = det ? (dx3 * dy2 - dx2 * dy3) / det : 0, h = det ? (dx1 * dy3 - dx3 * dy1) / det : 0;
  return [x1 - x0 + g * x1, x3 - x0 + h * x3, x0, y1 - y0 + g * y1, y3 - y0 + h * y3, y0, g, h];
}
// ---------------------------------------------------------------- a surface's viewport (#972)
// Its input region's place and size in canvas px, and the 1:1 switch, for the Outputs window's
// current surface.
function viewportBox(points, [w, h]) {      // its bounding box, canvas px: [x, y, width, height]
  const xs = points.map(p => p[0] * w), ys = points.map(p => p[1] * h), x = Math.min(...xs), y = Math.min(...ys);
  return [x, y, Math.max(...xs) - x, Math.max(...ys) - y];
}
// `points` with number i of viewportBox (0 x, 1 y, 2 width, 3 height) made `value` px: a place moves
// them all as far, a size scales them from the left or top edge
function viewportSet(points, size, i, value) {
  const px = points.map(p => [p[0] * size[0], p[1] * size[1]]), box = boxOf(px), to = box.slice(), a = i % 2;
  if (i < 2) to[a + 2] += value - box[a];
  to[a] = i < 2 ? value : box[a];
  if (i > 1) to[a + 2] = box[a] + value;
  return points.map((p, n) => p.map((v, b) => (b === a ? boxFit(px, box, to)[n][a] / size[a] : v)));
}
// The largest part of `box` ([x, y, width, height], canvas px) in the shape `shape`, in its middle and on
// whole px: what fills an output of that shape, nothing stretched and no black bars. The host's own,
// for an output being added, is new_output.filling
function viewportIn([x, y, w, h], shape) {
  const wide = Math.max(1, Math.min(w, Math.round(h * shape))), high = Math.max(1, Math.min(h, Math.round(w / shape)));
  return [x + Math.floor((w - wide) / 2), y + Math.floor((h - high) / 2), wide, high];
}
// The viewport that fills an output of the shape `shape` from the canvas ([w, h] px), its middle as near
// as that allows to where `points` had it: its four corners, 0..1
function viewportFill(points, [w, h], shape) {
  const box = viewportBox(points, [w, h]), [, , wide, high] = viewportIn([0, 0, w, h], shape);
  const at = (from, long, all, size) => Math.round(Math.min(Math.max(from + (long - size) / 2, 0), all - size));
  return viewportCorners([at(box[0], box[2], w, wide), at(box[1], box[3], h, high), wide, high], [w, h]);
}
function viewportCorners([x, y, wide, high], [w, h]) {
  return [[x, y], [x + wide, y], [x + wide, y + high], [x, y + high]].map(p => [p[0] / w, p[1] / h]);
}
// An output takes the size of the screen it is on, `size` px: its Width and Height, and, where it is drawn
// straight (Fit to a surface off), its viewport the shape that gives it, so the picture fills the screen
// and isn't stretched: the largest part in that shape of what it showed. A 1:1 one stays 1:1 while the
// canvas ([w, h] px) is large enough. With Fit to a surface on, the viewport is part of a calibration and stays
async function outputTakesSize(inst, size, canvas) {
  const {fit, surfaces: [x]} = inst.mapping.mapping;
  if (fit === false && !(x.pixels && size.every((v, a) => v <= canvas[a]))) {
    const box = x.pixels ? [0, 0, ...canvas] : viewportBox(x.from, canvas), to = viewportIn(box, size[0] / size[1]);
    const r = await outputsEdit([{op: "map_points", id: inst.id, surface: x.id, which: "from", hand: true,
                                  points: viewportCorners(to, canvas).map(([px, py], i) => [i + 1, px, py])}]);
    if (!r.ok) return r;                    // locked: its size stays too, or the picture would be stretched
  }
  for (const [i, id] of ["width", "height"].entries()) await send(paramAddress(inst.id, id), size[i]);
  return {ok: true};
}
// Whether an output's size was never set, so it is still the canvas's: a screen chosen for it gives it
// the screen's. Not with Fit to a surface on, as its corners were set at the size it has
function outputUnsized(inst) {
  return !!(inst && inst.mapping) && inst.mapping.mapping.fit === false
    && ["width", "height"].every(id => inst.params.some(p => p.id === id && p.following));
}
// The shape the viewport of surface `x` keeps, as width over height: its output's ([w, h] px); or,
// where its corners on the output are an upright rectangle over part of it, that part's. A quarter
// turn swaps them. Fit to a surface off (`fitted` false), it is drawn straight over all of it
function viewportShape(x, [w, h], fitted) {
  if (!fitted || !x.to) return w / h;
  const [l, t, r, b] = boxOf(x.to), on = (v, a, c) => Math.min(Math.abs(v - a), Math.abs(v - c)) < 1e-6;
  if (r > l && b > t && x.to.every(p => on(p[0], l, r) && on(p[1], t, b))) { w *= r - l; h *= b - t; }
  return (x.turn || 0) % 2 ? h / w : w / h;
}
// whether a viewport keeps that shape as it is resized: Lock shape, kept on this computer (#974)
function viewportKeeps() { return localStorage.getItem("lumensynth.viewport.shape") !== "free"; }
// Where point p of the picture (0..1) shows on the output of surface `x`, fitted to it: through its
// viewport, turn, flips, mesh (straight between its points, so near enough in a smooth one) and corners
function viewportOut(x, p) {
  let [u, v] = quadUnit(x.from)(...p);
  for (let i = 0; i < (x.turn || 0); i++) [u, v] = [1 - v, u];
  if (x.flip[0]) u = 1 - u;
  if (x.flip[1]) v = 1 - v;
  const m = x.mesh;
  if (m) {
    const lines = what => m[`${what}_at`] || Array.from({length: m[what] + 1}, (_, i) => i / m[what]);
    const cell = (t, at) => { let i = 0; while (i < at.length - 2 && t > at[i + 1]) i++; return [i, (t - at[i]) / (at[i + 1] - at[i])]; };
    const [c, s] = cell(u, lines("cols")), [r, t] = cell(v, lines("rows")), q = (i, j) => m.points[(r + i) * (m.cols + 1) + c + j];
    [u, v] = [0, 1].map(a => (1 - t) * ((1 - s) * q(0, 0)[a] + s * q(0, 1)[a]) + t * ((1 - s) * q(1, 0)[a] + s * q(1, 1)[a]));
  }
  return quadMap(x.to)(u, v);
}
// The controls: {el, show}. show({key: whose, points: its region, size: the canvas [w, h] px, output:
// its output's [w, h] px, shape (viewportShape's), pixels (when 1:1), why: why it can't be 1:1 (the
// host's), screen: the [w, h] px of the screen it is on where that isn't its own size, disabled}) or
// show(null). send("from", points) for a number typed or Fill canvas, send("pixels", [x, y] or null) for
// the switch, send("screen", [w, h]) to take the screen's size
function viewportControls(send) {
  const make = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const el = make("div", {className: "viewport"});
  let at = null, key = "";                  // what show() was last given
  let sent = null;                          // {is: {points?, pixels?}, until}: sent, and the host may not show it yet
  const inputs = [["X", "The viewport's left edge: canvas px from the canvas's left"],
                  ["Y", "The viewport's top edge: canvas px from the canvas's top"],
                  ["W", "The viewport's width, canvas px. With Lock shape on, the height goes with it. Typing one turns 1:1 off"],
                  ["H", "The viewport's height, canvas px. With Lock shape on, the width goes with it. Typing one turns 1:1 off"]].map(([name, title], i) => {
    const input = make("input", {type: "number", step: 1, ariaLabel: `Viewport ${name}`, title});
    input.dataset.field = name.toLowerCase();
    input.onchange = () => {
      if (!at || at.disabled) return;
      let value = Number(input.value);
      const box = viewportBox(at.points, at.size);
      if (input.value === "" || !isFinite(value) || (i > 1 && value < 1)) return void (input.value = shown(box[i]));
      if (at.pixels && i < 2) input.value = value = Math.round(value);     // a 1:1 viewport moves by whole px
      if (shown(value) === shown(box[i])) return;
      const typed = viewportSet(at.points, at.size, i, value);
      if (i < 2 || !viewportKeeps()) return void put("from", typed);
      const other = Math.max(1, Math.round(i === 2 ? value / at.shape : value * at.shape));
      put("from", viewportSet(typed, at.size, 5 - i, other));
    };
    const label = make("label", {title});
    label.append(name, input);
    el.append(label);
    return input;
  });
  const shown = v => String(Math.round(v * 100) / 100), told = ["", "", "", ""];      // what each field was last given
  // sent, and shown here as sent till the host shows it (a state asked for before may come after) or
  // for a second: the next number or switch then starts from it, not from what was there before
  function put(what, value) {
    const is = what === "from" ? {points: value} : {pixels: value || undefined};
    if (what === "pixels" && value) {       // 1:1: the output's size from there
      const [x, y] = value, [ow, oh] = at.output, [w, h] = at.size;
      is.points = [[x, y], [x + ow, y], [x + ow, y + oh], [x, y + oh]].map(([px, py]) => [px / w, py / h]);
    }
    sent = {is: {...(sent && sent.is), ...is}, until: Date.now() + 1000};
    at = {...at, ...is};
    send(what, value);
  }
  const caughtUp = v => Object.entries(sent.is).every(([k, x]) => (k === "points"
    ? v.points.every((p, n) => Math.abs(p[0] - x[n][0]) < 1e-6 && Math.abs(p[1] - x[n][1]) < 1e-6)
    : JSON.stringify(v.pixels) === JSON.stringify(x)));
  const keeps = make("input", {type: "checkbox", ariaLabel: "Lock shape", className: "keeps"});
  keeps.onchange = () => localStorage.setItem("lumensynth.viewport.shape", keeps.checked ? "locked" : "free");
  const keepsbox = make("label", {title: "On, W and H go together and a dragged corner keeps the viewport in its output's shape "
                                         + "(Shift frees it). Off, each is its own (then Shift keeps the shape)"});
  keepsbox.append(keeps, "Lock shape");
  const one = make("input", {type: "checkbox", ariaLabel: "1:1", className: "one"});
  one.onchange = () => at && !at.disabled
    && put("pixels", one.checked ? viewportBox(at.points, at.size).slice(0, 2).map(Math.round) : null);
  const onebox = make("label", {title: "One canvas px to one output px: the viewport is the output's size, its pixels "
                                       + "copied, not resampled, and it stays on them when the canvas grows"});
  onebox.append(one, "1:1");
  const fill = make("button", {type: "button", className: "small fill", textContent: "Fill canvas",
                               title: "Show the largest part of the canvas in this output's shape: no black bars, nothing stretched. "
                                      + "The sides, or the top and bottom, are cut where the shapes differ: drag it to choose what"});
  fill.onclick = () => at && !at.disabled && put("from", viewportFill(at.points, at.size, at.shape));
  const screen = make("button", {type: "button", className: "small screen", hidden: true,
                                 title: "Set the output's Width and Height to its screen's, so nothing is scaled to fit it or has black "
                                        + "bars. With Fit to a surface off, the viewport takes the screen's shape too"});
  screen.onclick = () => at && !at.disabled && at.screen && send("screen", at.screen);
  const why = make("span", {className: "why dim"});
  el.append(keepsbox, onebox, fill, screen, why);
  function show(v) {
    const whose = v ? v.key : "", other = whose !== key;
    if (sent && (other || !v || Date.now() > sent.until || caughtUp(v))) sent = null;
    if (sent) v = {...v, ...sent.is};
    at = v; key = whose;
    const box = v && viewportBox(v.points, v.size);
    inputs.forEach((input, i) => {
      input.disabled = !v || v.disabled;
      const text = v ? shown(box[i]) : "";
      const here = document.activeElement === input;
      if (here && !other && input.value !== told[i] && input.value !== text) return;       // being typed in
      told[i] = text;
      if (input.value === text) return;
      input.value = text;
      if (here) input.select();               // Tab from W to H, which W changed: all of it is still typed over
    });
    if (keeps.checked !== viewportKeeps()) keeps.checked = viewportKeeps();
    fill.disabled = screen.disabled = !v || v.disabled;
    const takes = v && v.screen ? `Use the screen's size (${v.screen.join(" × ")})` : "";
    if (screen.hidden !== !takes) screen.hidden = !takes;
    if (screen.textContent !== takes) screen.textContent = takes;
    one.checked = !!(v && v.pixels);
    one.disabled = !v || v.disabled || (!v.pixels && !!v.why);
    const refused = v && !v.pixels && v.why ? v.why : "";
    const text = refused && `No 1:1: ${refused.split(": ").pop()}`;
    if (why.textContent !== text) why.textContent = text;
    if (why.title !== refused) why.title = refused;
  }
  show(null);
  return {el, show};
}
// Dragging and setting viewports (#466, #972, #974; docs/adr/0011): one Viewport Out per edit, sent as
// a hand's, so the host refuses what is locked. take() starts a drag at p of a region of a scene, by the
// part of it a press is on (canvasPart, or the Input view's); move() sends that surface's
// "from" points, one in flight and then the latest position, inside one map_gesture, so a drag is one
// undo step. Its middle moves the viewport, 1:1 by whole canvas px; an edge moves that side alone and
// a corner two, on whole canvas px, which turns 1:1 off (boxSized). Sides land on the canvas's edges
// and the other regions' (boxLines). ahead(state): the drag's points as last sent, or null once the host
// shows them (a state asked for before the last send may come after it) or a second has gone since it
// was let go. nudge() moves a region by map_transform "from", in canvas px; false when it sends nothing.
// after() runs an Undo or a Redo (an async function): not mid-drag (the drag's next move would undo
// it); pressed as a drag is let go, before all of it has reached the host, it waits for it. Every edit
// goes out in order, the gesture's end too, so the next drag's start can't overtake it.
const canvasEdit = (() => {
  let drag = null;                          // {mapping, surface, part, x0, y0, points, box, size, one: 1:1, shape, lines}, px
  let sent = null;                          // {mapping, surface, points: [[n, x, y]...], x, y, until}: ahead()'s
  let inflight = false, pending = null, gesture = null;
  let steps = [];                           // undos and redos waiting for the drag just let go to land
  const edit = edits => outputsEdit(edits.map(e => ({...e, hand: true})));
  function take(region, part, p, scene) {
    const [w, h] = scene.size, points = region.points.map(q => [q[0] * w, q[1] * h]);
    steps = []; sent = null;
    drag = {mapping: region.mapping, surface: region.surface, part, x0: p[0] * w, y0: p[1] * h, points, box: boxOf(points),
            size: scene.size, one: !!region.pixels, shape: region.shape,
            lines: boxLines(scene.regions.filter(r => r !== region).map(r => r.points.map(q => [q[0] * w, q[1] * h])), scene.size)};
  }
  // The drag at p (0..1) of the picture: {mapping, surface, points: [[n, x, y], ...], x, y: the lines its
  // sides landed on, 0..1, or null}, or null. reach: how near they snap, canvas px (0: they don't);
  // keep: a corner keeps the shape; straight: a move goes along one axis, the one it has gone further on
  function move(p, {reach = 0, keep = false, straight = false} = {}) {
    if (!drag) return null;
    const {part, box, size: [w, h]} = drag, by = [p[0] * w - drag.x0, p[1] * h - drag.y0];
    let {lines} = drag, to, got;
    if (part[0] || part[1]) {
      got = boxSized(box, part, by, {shape: keep ? drag.shape : null, lines, reach});
      to = boxFit(drag.points, box, got.box);
    } else {
      if (straight) {
        const still = Math.abs(by[0]) >= Math.abs(by[1]) ? 1 : 0;
        by[still] = 0;
        lines = lines.map((l, a) => (a === still ? [] : l));
      }
      got = boxMoved(box, by, {lines, reach, whole: drag.one});
      to = drag.points.map(q => [q[0] + got.by[0], q[1] + got.by[1]]);
    }
    const points = to.map(([x, y], i) => [i + 1, x / w, y / h]);
    pending = [{op: "map_points", id: drag.mapping, surface: drag.surface, which: "from", points}];
    pump();
    sent = {mapping: drag.mapping, surface: drag.surface, points,
            x: got.x === null ? null : got.x / w, y: got.y === null ? null : got.y / h};
    return sent;
  }
  function ahead(s) {
    if (!sent || drag) return sent;
    const inst = (s.instances || []).find(i => i.id === sent.mapping);
    const now = inst && inst.mapping && inst.mapping.mapping.surfaces.find(x => x.id === sent.surface), near = (a, b) => Math.abs(a - b) < 1e-6;
    if (Date.now() > sent.until || !now || sent.points.every(([n, x, y]) => near(now.from[n - 1][0], x) && near(now.from[n - 1][1], y))) sent = null;
    return sent;
  }
  function up() {
    if (!drag) return;
    drag = null;
    if (sent) sent.until = Date.now() + 1000;
    if (gesture && !inflight && !pending) endGesture();     // else the last send ends it
  }
  async function pump() {
    if (inflight || !pending) return;
    const edits = pending, id = edits[0].id;
    pending = null; inflight = true;
    const before = gesture && gesture !== id ? [{op: "map_gesture", id: gesture, gesture: "end"}] : [];
    const start = gesture === id ? [] : [{op: "map_gesture", id, gesture: "start"}];
    gesture = id;
    try { await edit(before.concat(start, edits)); } catch (err) { /* the app is stopping */ }
    inflight = false;
    if (pending) pump();
    else if (!drag && gesture) endGesture();
  }
  async function endGesture() {               // in the queue: a send after it waits for it
    const id = gesture;
    gesture = null; inflight = true;
    try {
      await edit([{op: "map_gesture", id, gesture: "end"}]);
      while (steps.length) await steps.shift()();
    } catch (err) { /* stopping */ }
    inflight = false;
    if (pending) pump();
  }
  function nudge(r, [dx, dy], step) {
    if (!r || r.locked) return false;
    edit([{op: "map_transform", id: r.mapping, which: "from", points: r.points.map((_, i) => [r.surface, i + 1]),
                  move: [dx * step, dy * step]}]).catch(() => { /* stopping */ });
  }
  function after(step) {
    if (drag) return;
    if (gesture || inflight) steps.push(step);
    else step().catch(() => { /* stopping */ });
  }
  return {take, move, ahead, up, nudge, after, dragging: () => !!drag};
})();
// The host's Overlap picture of the scene's picture (#464; Host.overlap: how many Mappings show
// each pixel), less the hidden Mappings (#465), stamped with the regions it is made from (not the
// selection), so the page asks again only when they, the picture or the canvas size change
function canvasOverlapUrl(scene) {
  const made = JSON.stringify([scene.picture, scene.size, scene.regions.map(r => [r.mapping, r.surface, r.points])
    .sort((a, b) => (a[0] + "/" + a[1] < b[0] + "/" + b[1] ? -1 : 1))]);
  let stamp = 2166136261;                   // FNV-1a
  for (let i = 0; i < made.length; i++) stamp = Math.imul(stamp ^ made.charCodeAt(i), 16777619);
  const hide = (scene.hidden || []).length ? `&hide=${scene.hidden.map(encodeURIComponent).join(",")}` : "";
  return `/api/canvas/overlap.png?picture=${encodeURIComponent(scene.picture || "")}${hide}&v=${(stamp >>> 0).toString(36)}`;
}
// An Overlap picture's counts (w x h, row by row) as the shading drawn over the input picture,
// RGBA, as the scan coverage view shades its: no Mapping (a gap) dimmed, two or more (an
// Overlap) striped light, one left clear
function canvasShade(count, w, h) {
  const out = new Uint8ClampedArray(w * h * 4);
  for (let y = 0, i = 0; y < h; y++)
    for (let x = 0; x < w; x++, i++) {
      const n = count[i], o = i * 4;
      if (n === 0) out[o + 3] = 150;
      else if (n >= 2 && ((x + y) >> 2) % 2 === 0) { out[o] = out[o + 1] = out[o + 2] = 255; out[o + 3] = 110; }
    }
  return out;
}
// ---------------------------------------------------------------- All outputs (#463, #974)
// What the Outputs window shows with no output open (docs/adr/0011; GLOSSARY "Outputs"): the input
// picture most surfaces take, with every output's viewports outlined on it (canvasScene) and shaded from
// the host's Overlap picture (gaps dimmed, Overlaps striped: canvasShade, #464). The window (mapping.js)
// has the stage, its view and its presses; this has what they show.
// build(redraw): {picker, shade} for the window to place: the menu of the input pictures, there with two
// or more wired (#467: this page's pick, not saved), and the shading's canvas. look(s, id, surface): the
// scene now, that output and surface picked, a drag ahead of the host. show(s, scene): the menu and the
// shading as they are for it. feed(s, scene): the Viewer feed's key for its picture (viewer_feed.py), as
// what is wired into the first input that takes it, or null. empty(s, scene): why there is none, or "".
const canvasView = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let picker, shade, redraw, chosen = null, pickerSig = "";
  let shaded = null, shading = false;       // the Overlap picture's URL drawn in shade, and one loading
  const wires = s => (s.graph && s.graph.wires) || [];
  function build(again) {
    redraw = again;
    picker = el("select", {className: "picture-pick", hidden: true, ariaLabel: "Picture",
                           title: "The input picture shown: the surfaces taking another aren't drawn (this page only: not saved)"});
    picker.onchange = () => { chosen = picker.value; redraw(); };
    shade = el("canvas", {className: "shade", hidden: true});
    return {picker, shade};
  }
  function look(s, id, surface) {
    const scene = canvasScene(s, id, mappingList.drawn(s), chosen, surface);
    if (scene.picture !== chosen) chosen = null;    // no longer wired into any: the default, from now on
    const a = canvasEdit.ahead(s), moved = a && scene.regions.find(r => r.mapping === a.mapping && r.surface === a.surface);
    if (moved) moved.points = a.points.map(([, x, y]) => [x, y]);
    return scene;
  }
  function feed(s, scene) {
    const outs = new Set((s.instances || []).filter(i => i.mapping).map(i => i.id));
    const w = wires(s).find(w => scene.picture && w.from[0] === scene.picture && outs.has(w.to[0]) && /^picture\d+$/.test(w.to[1]));
    return w ? `mapping:${w.to[0]}/${w.to[1].slice("picture".length)}` : null;
  }
  function empty(s, scene) {
    if (scene.picture) return "";
    return scene.hidden.length === (s.instances || []).filter(i => i.mapping).length
      ? "Every output is hidden: H in the list shows one again" : "Nothing is wired into any Viewport Out";
  }
  function show(s, scene) {
    const p = canvasPicker(scene), sig = JSON.stringify(p);
    if (sig !== pickerSig) {
      pickerSig = sig;
      picker.hidden = p.hidden;
      picker.replaceChildren(...p.options.map(o => el("option", {value: o.value, textContent: o.label, selected: o.selected, disabled: o.disabled})));
    }
    const url = canvasOverlapUrl(scene);    // the shading, asked for again when its regions change
    if (url === shaded || shading) return;
    shading = true;
    const next = new Image();
    next.onload = () => {
      const w = next.naturalWidth, h = next.naturalHeight, c = el("canvas", {width: w, height: h});
      const g = c.getContext("2d", {willReadFrequently: true});
      g.drawImage(next, 0, 0);
      const grey = g.getImageData(0, 0, w, h).data, count = new Uint8Array(w * h);
      for (let i = 0; i < count.length; i++) count[i] = Math.round(grey[i * 4] / 64);   // 64 a Mapping (App.overlap_png)
      Object.assign(shade, {width: w, height: h});
      shade.getContext("2d").putImageData(new ImageData(canvasShade(count, w, h), w, h), 0, 0);
      shade.hidden = false; shaded = url; shading = false;
      redraw();                             // the regions may have moved meanwhile
    };
    next.onerror = () => { shade.hidden = true; shaded = url; shading = false; };   // none rather than an old one; not again until the regions change
    next.src = url;
  }
  return {build, look, show, feed, empty};
})();
