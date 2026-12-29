// ---------------------------------------------------------------- the Mappings list (#463)
// The patch's Mappings, their colours and which one is picked: one component (docs/adr/0011), so
// the Canvas view, the Mapping pane and, later, a venue view (#290) show the same Mappings with
// the same pick. The pick is the shared selection a node-graph click sets (POST /api/select:
// state's "selection"): the Mapping selected last anywhere, else the one picked before, else the
// patch's first. select() picks a Mapping (and its surface, map_select, sent first so the Mapping
// pane finds it picked when it follows): front true brings the Mapping pane's tab forward as a
// node-graph click does; false (a click in the Canvas view, which is that pane's tab) leaves
// every tab as it is.
// Each row's controls (#465): setColour (a palette colour: the colour edit, a node-graph undo
// step), lock (the lock edit, saved and undoable too; only the Canvas view respects it), flip (the
// Mapping's own edit, test_card or blackout parameter, as the Mapping pane's buttons set them),
// and solo and hide, the page's view state: kept here only, so not saved, not undoable and gone
// after a reload. drawn() is what they leave on the canvas: the solo Mapping alone, else every
// Mapping not hidden.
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
  const setColour = (id, c) => api("/api/edit", {edits: [{op: "color", id, color: c}]});
  const lock = (id, locked) => api("/api/edit", {edits: [{op: "lock", id, locked: !!locked}]});
  const flipped = {};                      // "id/pid" -> {value, at}: the value sent last
  function flip(s, id, pid) {               // a toggle parameter of Mapping id: on if off, else off
    const inst = all(s).find(i => i.id === id), key = `${id}/${pid}`;
    if (!inst) return Promise.resolve();
    const last = flipped[key], was = last && last.at > Date.now() - 1000 ? last.value : on(inst, pid);
    flipped[key] = {value: !was, at: Date.now()};   // a second press before the state comes flips it back (as the Mapping pane's)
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
  // a row per Mapping, in patch order: {id, name, colour, size (its output's, as text), selected,
  // solo, hidden, locked, fitted (Fit to a surface, #973), edit, test_card, blackout}
  const rows = s => {
    const now = follow(s);
    return all(s).map(i => ({id: i.id, name: i.name, colour: colour(i), size: i.mapping.size.join(" × "), selected: i.id === now,
                             solo: i.id === soloed, hidden: hidden.has(i.id), locked: !!i.mapping.locked,
                             fitted: i.mapping.mapping.fit !== false,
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

// The Canvas view's picture and regions (#463): the input picture picked (#467: the instance id
// `pick`, the page's own view state), else, as when the pick is no longer wired into any Mapping,
// the one most of the patch's surfaces take (the instance wired into their Mapping's picture<n>;
// on a tie the first found, patch order; none wired: the surfaces taking nothing)
// and, over it, every visible surface's input region ("from") of every Mapping that takes that
// picture: {picture: instance id or null, size: the canvas [w, h] px, regions: [{mapping,
// surface, points: [[x, y] 0..1, ...], colour, label, selected, locked}], hidden: [the Mappings
// left out, sorted], pictures: [{id, name, surfaces: how many take it}, every instance wired into
// a Mapping's picture<n>, patch order], takes: {Mapping id: "takes Bus 2" for a Mapping with
// surfaces on another (wired) picture, "also takes Bus 2" when some are on this one}}, drawn in that order
// (the selected Mapping's last, on top). shown: the ids of the Mappings drawn (mappingList.drawn:
// solo and hide, #465), null for all. A region is a polygon of any number of points (#290, "Ready
// for 3D"), and canvasHit tests it as one.
function canvasScene(s, selected, shown = null, pick = null) {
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
    label: `${inst.name} / ${x.name || x.id}`, selected: inst.id === selected, locked: !!inst.mapping.locked,
    ...(x.pixels ? {pixels: x.pixels.slice()} : {})}));
  return {picture, size: s.canvas, regions: regions.filter(r => !r.selected).concat(regions.filter(r => r.selected)),
          hidden: mappings.filter(i => !drawn.includes(i)).map(i => i.id).sort(), pictures, takes};
}
// The picker at the top of the Canvas view (#467): an option per picture wired into a Mapping, by
// name, the scene's picked; hidden when there is nothing else to pick. Showing none (the Mappings
// drawn take nothing): a "No picture" option first, picked but not pickable, so each wired one is.
function canvasPicker(scene) {
  const options = scene.pictures.map(p => ({value: p.id, label: p.name, selected: p.id === scene.picture, disabled: false}));
  if (!options.some(o => o.selected)) options.unshift({value: "", label: "No picture", selected: true, disabled: true});
  return {hidden: options.length < 2, options};
}
function insidePolygon(points, [x, y]) {    // even-odd ray casting, any number of points
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
// the region at a point of the picture (0..1) that can be picked: the one drawn on top there not
// of a locked Mapping (#465), or null
function canvasHit(scene, p) {
  for (let i = scene.regions.length - 1; i >= 0; i--)
    if (!scene.regions[i].locked && insidePolygon(scene.regions[i].points, p)) return scene.regions[i];
  return null;
}
// the regions as SVG markup for a picture drawn w x h px: each polygon outlined in its Mapping
// colour (a locked Mapping's dashed, its label after a lock), its label at its middle, or lines
// below that where it would cover a label before it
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
    // the selected Mapping's corners, to drag (#466): not a locked one's
    const handles = !r.selected || r.locked ? "" : pts.map(([x, y], i) =>
      `<circle class="handle" ${ids} data-corner="${i + 1}" cx="${num(x)}" cy="${num(y)}" r="5" stroke="${r.colour}"></circle>`).join("");
    return `<polygon class="region${cls}" ${ids} points="${pts.map(p => p.map(num).join(",")).join(" ")}" `
      + `stroke="${r.colour}" fill="${r.colour}"><title>${esc(tip)}</title></polygon>`
      + `<text class="label${r.selected ? " selected" : ""}" x="${num(cx)}" y="${num(cy)}" fill="${r.colour}">${esc(label)}</text>`
      + handles;
  }).join("");
}
// The corner of a region that can be picked nearest a point of the picture (0..1), within
// `reach` ([rx, ry], picture-relative: a handle's radius on screen): {region, n (1-based)}, the
// region drawn on top first, none of a locked Mapping's (#466); or null. Any number of points.
function canvasCorner(scene, p, [rx, ry]) {
  for (let i = scene.regions.length - 1; i >= 0; i--) {
    const region = scene.regions[i];
    if (region.locked) continue;
    let best = null;
    region.points.forEach(([x, y], k) => {
      const d = ((x - p[0]) / rx) ** 2 + ((y - p[1]) / ry) ** 2;
      if (d <= 1 && (!best || d < best.d)) best = {d, n: k + 1};
    });
    if (best) return {region, n: best.n};
  }
  return null;
}
// The region the Canvas view's arrows nudge: the selected Mapping's surface the host has picked
// (map_select), else its first drawn; null when none is drawn
function canvasTarget(scene, s) {
  const mine = scene.regions.filter(r => r.selected);
  if (!mine.length) return null;
  const inst = (s.instances || []).find(i => i.id === mine[0].mapping), picked = inst && inst.mapping.selected;
  return mine.find(r => r.surface === picked) || mine[0];
}
// ---------------------------------------------------------------- a surface's viewport (#972)
// Its input region's place and size in canvas px, and the 1:1 switch: the Canvas view (the picked
// Mapping's surface, canvasTarget) and the Mapping pane (the current one) show the same controls.
function viewportBox(points, [w, h]) {      // its bounding box, canvas px: [x, y, width, height]
  const xs = points.map(p => p[0] * w), ys = points.map(p => p[1] * h), x = Math.min(...xs), y = Math.min(...ys);
  return [x, y, Math.max(...xs) - x, Math.max(...ys) - y];
}
// `points` with number i of viewportBox (0 x, 1 y, 2 width, 3 height) made `value` px: a place moves
// them all as far, a size scales them from the left or top edge (one with no size opens there, its
// corners to the side their number says)
function viewportSet(points, size, i, value) {
  const box = viewportBox(points, size), a = i % 2;
  return points.map((p, n) => {
    const q = p.slice(), far = a ? n > 1 : n === 1 || n === 2;   // on the bottom (down), the right (across)
    q[a] = i < 2 ? p[a] + (value - box[a]) / size[a]
      : (box[a] + (box[i] > 1e-6 ? (p[a] * size[a] - box[a]) * value / box[i] : far ? value : 0)) / size[a];
    return q;
  });
}
// the lines a dragged viewport's edges snap to: the canvas's edges and those of `regions`, the other
// viewports, across and down: [[x, ...], [y, ...]]
function viewportLines(regions) {
  return [0, 1].map(a => [0, 1, ...regions.flatMap(r => {
    const v = r.points.map(p => p[a]);
    return [Math.min(...v), Math.max(...v)];
  })]);
}
// how far `values` (dragged corners' places on one axis) are to go for the nearest to land on one of
// `lines` within `reach`: 0 for none
function viewportShift(values, lines, reach) {
  let by = 0, near = reach;
  for (const v of values) for (const line of lines) if (Math.abs(line - v) <= near) { near = Math.abs(line - v); by = line - v; }
  return by;
}
// The controls: {el, show}. show({key: whose, points: its region, size: the canvas [w, h] px, output:
// its output's [w, h] px, pixels (when 1:1), why: why it can't be 1:1 (the host's), disabled}) or
// show(null). send("from", points) for a number typed, send("pixels", [x, y] or null) for the switch
function viewportControls(send) {
  const make = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const el = make("div", {className: "viewport"});
  let at = null, key = "";                  // what show() was last given
  let sent = null;                          // {is: {points?, pixels?}, until}: sent, and the host may not show it yet
  const inputs = [["X", "The viewport's left edge: canvas px from the canvas's left"],
                  ["Y", "The viewport's top edge: canvas px from the canvas's top"],
                  ["W", "The viewport's width, canvas px. Typing one turns 1:1 off"],
                  ["H", "The viewport's height, canvas px. Typing one turns 1:1 off"]].map(([name, title], i) => {
    const input = make("input", {type: "number", step: 1, ariaLabel: `Viewport ${name}`, title});
    input.dataset.field = name.toLowerCase();
    input.onchange = () => {
      if (!at || at.disabled) return;
      let value = Number(input.value);
      const box = viewportBox(at.points, at.size);
      if (input.value === "" || !isFinite(value) || (i > 1 && value < 1)) return void (input.value = shown(box[i]));
      if (at.pixels && i < 2) input.value = value = Math.round(value);     // a 1:1 viewport moves by whole px
      if (shown(value) !== shown(box[i])) put("from", viewportSet(at.points, at.size, i, value));
    };
    const label = make("label", {title});
    label.append(name, input);
    el.append(label);
    return input;
  });
  const shown = v => String(Math.round(v * 100) / 100);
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
  const one = make("input", {type: "checkbox", ariaLabel: "1:1"});
  one.onchange = () => at && !at.disabled
    && put("pixels", one.checked ? viewportBox(at.points, at.size).slice(0, 2).map(Math.round) : null);
  const onebox = make("label", {title: "One canvas px to one output px: the viewport is the output's size, its pixels "
                                       + "copied, not resampled, and it stays on them when the canvas grows"});
  onebox.append(one, "1:1");
  const why = make("span", {className: "why dim"});
  el.append(onebox, why);
  function show(v) {
    const whose = v ? v.key : "", other = whose !== key;
    if (sent && (other || !v || Date.now() > sent.until || caughtUp(v))) sent = null;
    if (sent) v = {...v, ...sent.is};
    at = v; key = whose;
    const box = v && viewportBox(v.points, v.size);
    inputs.forEach((input, i) => {
      input.disabled = !v || v.disabled;
      const text = v ? shown(box[i]) : "";
      if ((other || document.activeElement !== input) && input.value !== text) input.value = text;
    });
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
// Editing on the Canvas view (#466; docs/adr/0011): one Mapping per edit, with the edits the
// Mapping pane sends. down() on a corner of the picked Mapping's regions (their handles) drags
// that corner, else on a region (canvasHit) one of its corners, if near, or all of them, so a
// corner under the region on top isn't taken from it; move() sends map_points "which": "from" for that Mapping and
// surface, one in flight and then the latest position, inside one map_gesture, so a drag is one
// undo step. nudge() moves the selected region (canvasTarget) by map_transform "from", in canvas
// px; false when it sends nothing. A locked Mapping's regions start neither (canvasCorner and
// canvasHit skip them). undo() and redo() act on the last Mapping edited here: false (not taken)
// before any, and nothing mid-drag (the drag's next move would undo it); pressed as a drag is let
// go, before all of it has reached the host, they wait for it. Every edit goes out in order, the
// gesture's end too, so the next drag's start can't overtake it.
// Viewports (#972): with `snap` (radii, picture-relative) a dragged region's edges, or a corner, land
// on the canvas's edges and the other regions'. A 1:1 region moves by whole canvas px; a corner of it
// resizes it as a rectangle, which turns 1:1 off. set() sends a typed or switched one.
const canvasEdit = (() => {
  let drag = null;                          // {mapping, surface, ns: corners moved, start: their points, x0, y0,
                                            //  points: all of them, size: the canvas, one: 1:1, lines}
  let inflight = false, pending = null, gesture = null, last = null;
  let steps = [];                           // undos and redos waiting for the drag just let go to land
  const edit = edits => api("/api/edit", {edits});
  function down(scene, p, reach) {
    const hit = canvasHit(scene, p);
    const corner = canvasCorner({regions: scene.regions.filter(r => r.selected)}, p, reach)
      || (hit && canvasCorner({regions: [hit]}, p, reach));
    const region = corner ? corner.region : hit;
    if (!region) return null;
    const ns = corner ? [corner.n] : region.points.map((_, i) => i + 1);
    steps = [];
    drag = {mapping: region.mapping, surface: region.surface, ns, start: ns.map(n => region.points[n - 1].slice()),
            x0: p[0], y0: p[1], points: region.points.map(q => q.slice()), size: scene.size, one: !!region.pixels,
            lines: viewportLines(scene.regions.filter(r => r !== region))};
    return region;
  }
  // a 1:1 region's corner n at (x, y): a rectangle still, its opposite corner held, on whole px
  function resized(n, x, y) {
    const [w, h] = drag.size, held = drag.points[(n + 1) % 4], left = k => k === 1 || k === 4, top = k => k <= 2;
    const whole = (v, over) => Math.round(v * over) / over;
    const nx = whole(left(n) ? Math.min(x, held[0] - 1 / w) : Math.max(x, held[0] + 1 / w), w);
    const ny = whole(top(n) ? Math.min(y, held[1] - 1 / h) : Math.max(y, held[1] + 1 / h), h);
    return [1, 2, 3, 4].map(k => [k, left(k) === left(n) ? nx : held[0], top(k) === top(n) ? ny : held[1]]);
  }
  function move(p, snap = null) {           // the dragged region's points now ([[n, x, y]...]), or null
    if (!drag) return null;
    let dx = p[0] - drag.x0, dy = p[1] - drag.y0;
    if (snap) {
      const by = a => viewportShift(drag.start.map(q => q[a] + (a ? dy : dx)), drag.lines[a], snap[a]);
      dx += by(0); dy += by(1);
    }
    let points;
    if (drag.one && drag.ns.length === 1) points = resized(drag.ns[0], drag.start[0][0] + dx, drag.start[0][1] + dy);
    else {
      if (drag.one) {                       // from its top-left, a whole px of the canvas
        const [w, h] = drag.size, [x, y] = drag.start[0];
        dx = Math.round((x + dx) * w) / w - x; dy = Math.round((y + dy) * h) / h - y;
      }
      points = drag.ns.map((n, i) => [n, drag.start[i][0] + dx, drag.start[i][1] + dy]);
    }
    pending = [{op: "map_points", id: drag.mapping, surface: drag.surface, which: "from", points}];
    pump();
    return {mapping: drag.mapping, surface: drag.surface, points};
  }
  function up() {
    if (!drag) return;
    drag = null;
    if (gesture && !inflight && !pending) endGesture();     // else the last send ends it
  }
  async function pump() {
    if (inflight || !pending) return;
    const edits = pending, id = edits[0].id;
    pending = null; inflight = true;
    const before = gesture && gesture !== id ? [{op: "map_gesture", id: gesture, gesture: "end"}] : [];
    const start = gesture === id ? [] : [{op: "map_gesture", id, gesture: "start"}];
    gesture = id; last = id;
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
      while (steps.length) await edit([{op: steps.shift(), id}]);
    } catch (err) { /* stopping */ }
    inflight = false;
    if (pending) pump();
  }
  function nudge(scene, s, [dx, dy], step) {
    const r = canvasTarget(scene, s);
    if (!r || r.locked) return false;
    last = r.mapping;
    edit([{op: "map_transform", id: r.mapping, which: "from", points: r.points.map((_, i) => [r.surface, i + 1]),
                  move: [dx * step, dy * step]}]).catch(() => { /* stopping */ });
  }
  function set(mapping, what) {             // a viewport typed, or its 1:1 switched (#972): one undo step
    last = mapping;
    edit([what]).catch(() => { /* stopping */ });
  }
  const undoRedo = op => () => {
    if (!last) return false;
    if (drag) return;
    if (gesture || inflight) { steps.push(op); return; }
    edit([{op, id: last}]).catch(() => { /* stopping */ });
  };
  return {down, move, up, nudge, set, undo: undoRedo("map_undo"), redo: undoRedo("map_redo"),
          dragging: () => !!drag || !!gesture, last: () => last};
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
// What Fit takes into the Canvas view (#958): the picture and every point of every region drawn,
// [x0, y0, x1, y1] in picture fractions. A point thrown far off counts no further than 10 pictures
// out, so the picture never shrinks to nothing (as the Mapping pane's contentBox does)
function canvasBox(regions) {
  const box = [0, 0, 1, 1];
  for (const region of regions)
    for (const p of region.points)
      for (let i = 0; i < 2; i++) {
        const v = Math.min(Math.max(p[i] || 0, -10), 11);
        box[i] = Math.min(box[i], v); box[i + 2] = Math.max(box[i + 2], v);
      }
  return box;
}
// ---------------------------------------------------------------- Canvas view (#463)
// The Canvas pane (docs/adr/0011; GLOSSARY "Canvas view"): the input
// picture most surfaces take (its box's thumbnail, /api/preview, retaken after an edit),
// at the canvas's shape, shaded from the host's Overlap picture (gaps dimmed,
// Overlaps striped: canvasShade, #464), with every Mapping's input regions outlined on top
// (canvasScene) and the Mappings list beside it (mappingList). With two or more input pictures wired
// into the Mappings, a picker at the top shows another (#467: the page's own, not saved); the
// surfaces taking another picture aren't drawn, and their rows say which. A click on a region or a row picks
// that Mapping and its surface for every pane (the Mapping pane, the Parameters pane, the node
// graph's Viewers following the last Preview); a double-click brings the Mapping pane forward
// too. The picked Mapping is drawn on top, highlighted, with a handle on each corner, and so is
// its row. Dragging a corner, or a region's inside, moves them (canvasEdit, #466: one Mapping per
// edit, one undo step a drag); while its picture has the focus the arrows nudge the picked region
// and Ctrl+Z / Ctrl+Y undo and redo the last Mapping edited here (keys.py's Canvas scope). It
// follows the host's state, so changes from the Mapping pane, OSC or another window show.
// The picture moves as the Mapping pane's stage does (#958, #955, with its sums: mapping.js's
// MAP_VIEW, mapFit, mapZoom, mapReach and mapSees): panned and zoomed as Mouse navigation says,
// with scrollbars while something is out of view, and Fit (the button, F, Ctrl/Cmd+0) for the
// picture and every region. The view is this window's, not saved.
const canvasPane = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let box, says, stage, frame, img, shade, svg, list, none, state = null, scene = null, listSig = "";
  let picker, chosen = null, pickerSig = "";   // the picture picker (#467) and its pick: this page's only, not saved
  let viewport;                             // the picked region's numbers and 1:1 switch (#972)
  let shaded = null, shading = false;       // the Overlap picture's URL drawn in shade, and one loading
  let shown = {src: null, frame: -1}, loading = false, fw = 1, fh = 1;
  // the views, one for each canvas size and picture shown: {box} follows the stage, fitting it
  // (Fit), until a pan or zoom makes it {s, x, y}; placed: the one on screen; panning: a pan drag
  let views = {}, placed = null, panning = null, zooming = null, fitBtn, patchSeen = null;
  const bars = {}, reach = {};              // the scrollbars "x" and "y", and how far each goes (mapReach)
  const NARROW = 480;                       // px: a pane narrower than this has the list below the picture
  const HANDLE_PX = 8, MOVE_PX = 3;         // on screen: how near a corner picks it; how far before a press is a drag
  const SNAP_PX = 10;                       // ... how near a dragged edge snaps, as in the Mapping pane
  // a drag's points as last sent {mapping, surface, points: [[n, x, y]], until}, drawn till the host
  // shows them (a state asked for before the last send may come after it) or for a second after it; the press
  let live = null, press = null;
  const shows = (s, d) => {
    const inst = (s.instances || []).find(i => i.id === d.mapping);
    const x = inst && inst.mapping && inst.mapping.mapping.surfaces.find(x => x.id === d.surface);
    return !!x && d.points.every(([n, px, py]) => x.from[n - 1] && Math.abs(x.from[n - 1][0] - px) < 1e-6
                                                   && Math.abs(x.from[n - 1][1] - py) < 1e-6);
  };
  // its keys (keys.py's Canvas scope), while the focus is inside its picture
  keyBindings.pane("canvas", {contains: t => !!(t && t.closest && t.closest(".canvas-stage"))});
  keyBindings.on("canvas_undo", () => canvasEdit.undo());
  keyBindings.on("canvas_redo", () => canvasEdit.redo());
  for (const [way, d] of Object.entries({left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]})) {
    for (const [size, step] of [["", "step"], ["_more", "shift"], ["_less", "alt"]]) {
      keyBindings.on(`canvas_nudge_${way}${size}`, () => {
        if (!scene || !state) return false;
        return canvasEdit.nudge(scene, state, d, CFG.mapping.nudge[step]);
      });
    }
  }
  // its view's (#958): taken during a drag too, where they do nothing, so that Ctrl+- never zooms
  // the page and moves the stage under the pointer
  const viewKey = fn => () => { if (!placed) return false; fn(); };
  keyBindings.on("canvas_fit", viewKey(fitView));
  keyBindings.on("canvas_zoom_in", viewKey(() => zoomBy(1.25)));
  keyBindings.on("canvas_zoom_out", viewKey(() => zoomBy(1 / 1.25)));
  function build() {
    box = el("div", {className: "box", id: "canvas"});
    box.append(el("h2", {textContent: "Canvas"}));
    picker = el("select", {className: "picture-pick", hidden: true,
                           title: "The input picture shown: the surfaces taking another aren't drawn (this page only: not saved)"});
    picker.onchange = () => { chosen = picker.value; draw(); };
    fitBtn = el("button", {className: "small", textContent: "Fit"});
    fitBtn.onclick = () => { stage.focus({preventScroll: true}); fitView(); };     // its keys go on with the view
    const head = el("div", {className: "canvas-head"});
    head.append(picker, fitBtn);
    box.append(head);
    viewport = viewportControls((what, value) => {
      const r = scene && canvasTarget(scene, state);
      if (!r || r.locked) return;
      canvasEdit.set(r.mapping, {id: r.mapping, surface: r.surface, ...(what === "pixels" ? {op: "map_surface", pixels: value}
        : {op: "map_points", which: "from", points: value.map(([x, y], i) => [i + 1, x, y])})});
    });
    box.append(viewport.el);
    says = el("div", {className: "hint"});
    const body = el("div", {className: "canvas-body"});
    stage = el("div", {className: "canvas-stage", tabIndex: 0});
    frame = el("div", {className: "canvas-frame"});
    img = el("img", {alt: ""});
    none = el("div", {className: "none"});
    svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    shade = el("canvas", {className: "shade"});
    frame.append(img, none, shade, svg);
    bars.x = makeBar("x"); bars.y = makeBar("y");
    stage.append(frame, bars.x, bars.y);
    list = el("ul", {className: "canvas-list", title: "The patch's Viewport Outs: click one to pick it, double-click to edit it in the Outputs pane"});
    body.append(stage, list);
    box.append(says, body);
    const where = e => {                    // the pointer on the picture, 0..1 (past them outside it)
      const r = frame.getBoundingClientRect();
      return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
    };
    // a press: a pan drag (Mouse navigation's, #455) from anywhere on the stage; else on a region (or
    // a corner of the picked one) it picks it and may drag it, a double-click's second press only
    // bringing the Mapping pane forward (ondblclick); else, where a drag on the background pans, that
    stage.onpointerdown = e => {
      if (!scene || !placed || press || panning) return;
      const pans = graphDrag(e, false, mouseNav) === "pan";
      if (!pans && e.button !== 0) return;
      stage.focus({preventScroll: true});
      if (!pans) {
        const r = e.detail < 2 && canvasEdit.down(scene, where(e), [HANDLE_PX / fw, HANDLE_PX / fh]);
        if (r) {
          press = {x: e.clientX, y: e.clientY, moved: false};
          svg.setPointerCapture(e.pointerId);
          pick(r.mapping, r.surface, false);
          return;
        }
        if (graphDrag(e, true, mouseNav) !== "pan") return;
      }
      panning = {x: e.clientX, y: e.clientY, from: {s: placed.s, x: placed.x, y: placed.y}, moved: false};
      stage.setPointerCapture(e.pointerId);
    };
    stage.onpointermove = e => {
      const from = panning || press;
      if (!from || (!from.moved && Math.hypot(e.clientX - from.x, e.clientY - from.y) < MOVE_PX)) return;
      from.moved = true;
      if (panning) {
        const {s, x, y} = panning.from;
        stage.classList.add("panning");
        moveView({s, x: x + unzoom(e.clientX - panning.x), y: y + unzoom(e.clientY - panning.y)});
        return;
      }
      // Snap is the Mapping pane's button, and Ctrl/Cmd stops it during a drag as there
      const snaps = mapSnaps() && !e.ctrlKey && !e.metaKey;
      live = canvasEdit.move(where(e), snaps ? [SNAP_PX / fw, SNAP_PX / fh] : null);
      if (live) draw();
    };
    stage.onpointerup = stage.onpointercancel = stage.onlostpointercapture = () => {
      if (panning) { panning = null; stage.classList.remove("panning"); return; }
      if (!press) return;
      press = null;
      if (live) live.until = Date.now() + 1000;
      canvasEdit.up();
    };
    stage.ondblclick = e => {
      const r = scene && !e.target.closest(".canvas-scroll") && canvasHit(scene, where(e));
      if (r) pick(r.mapping, r.surface, true);
    };
    // the press's own default (a text selection, the middle button's autoscroll) is stopped here, not
    // at pointerdown: that would keep mousedown from the menu bar, and letting go of Alt would open it
    stage.addEventListener("mousedown", e => e.preventDefault());
    stage.addEventListener("contextmenu", e => {          // a right drag pans (#455); a Mac's Ctrl+click
      if (mouseNav.pan === "middle_right" || (e.button === 0 && e.ctrlKey)) e.preventDefault();
    });
    stage.addEventListener("wheel", onWheel, {passive: false});
    const watch = new ResizeObserver(() => {          // moved to another tile or window, or resized
      body.classList.toggle("narrow", body.clientWidth < NARROW);
      if (placed && stage.clientWidth && stage.clientHeight) placed.seen = true;    // nothing left in view: Fit
      if (state && stage.clientWidth) draw();       // hidden: the view is left alone
    });
    watch.observe(body);
    watch.observe(stage);
    $("parked").append(box);                // a pane: tiles places it
  }
  // ---- the view (#958)
  // The picture, placed as its view has it. A view follows the stage (Fit) until panned or zoomed,
  // then stays; while a region is dragged it holds still, whatever the stage does
  function placeFrame() {
    const [w, h] = scene.size, sw = stage.clientWidth, sh = stage.clientHeight, key = `${w}x${h} ${scene.picture}`;
    const same = !!placed && placed.key === key, held = same && !!press, points = scene.regions.flatMap(r => r.points);
    const fitted = () => { views[key] = {box: canvasBox(scene.regions)}; return mapFit(w, h, sw, sh, views[key].box); };
    let v = placed;
    if (!held) v = !views[key] ? fitted() : views[key].box ? mapFit(w, h, sw, sh, views[key].box) : views[key];
    let seen = !same || placed.seen;
    if (!held && sw && sh) {                // an undo or a resize left nothing in view: Fit
      const sees = mapSees(v, w * v.s, h * v.s, sw, sh, points);
      if (!sees && seen) v = fitted();
      else seen = sees;
    }
    placed = {key, s: v.s, x: v.x, y: v.y, w, h, sw, sh, seen};
    fw = Math.max(1, Math.round(w * v.s)); fh = Math.max(1, Math.round(h * v.s));
    Object.assign(frame.style, {left: v.x + "px", top: v.y + "px", width: fw + "px", height: fh + "px"});
    const pans = mouseNav.pan === "middle_right" ? "right-drag" : "Alt+drag";
    const tip = `Show the whole picture and every region (F); middle-drag or ${pans} pans, the wheel `
      + `${mouseNav.wheel === "pan" ? "pans" : "zooms"}, ${MAC ? "Cmd" : "Ctrl"} + and - zoom`;
    if (fitBtn.title !== tip) fitBtn.title = tip;
  }
  function moveView(v) {                    // a pan, zoom or scroll: the view stays where it is put
    views[placed.key] = {s: v.s, x: v.x, y: v.y};
    placed.seen = false;                    // moved away on purpose: no Fit for that
    draw();
  }
  function fitView() {                      // F, Ctrl+0, the Fit button: the picture and every region
    if (!placed || press || panning) return;
    views[placed.key] = {box: canvasBox(scene.regions)};
    draw();
  }
  function zoomAt(clientX, clientY, factor) {     // about that point of the window
    if (!placed || !stage.clientWidth || press || panning) return;
    const r = stage.getBoundingClientRect(), {w, h, sw, sh} = placed;
    moveView(mapZoom(placed, [unzoom(clientX - r.left), unzoom(clientY - r.top)], factor,
                     mapScale(w, h, sw, sh), mapFit(w, h, sw, sh, canvasBox(scene.regions)).s));
  }
  function zoomBy(factor) {                 // Ctrl/Cmd + and -: about the stage's middle
    const r = stage.getBoundingClientRect();
    zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor);
  }
  function onWheel(e) {                     // zooms about the pointer, or pans, as Mouse navigation says (#455)
    e.preventDefault();
    if (!placed || press || panning) return;          // the view holds still under a drag
    if (wheelDoes(e, mouseNav) === "pan") {
      const [dx, dy] = wheelPan(e);
      return moveView({s: placed.s, x: placed.x + unzoom(dx), y: placed.y + unzoom(dy)});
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
  // the scrollbars, as the Mapping pane's: there while the picture or a region is out of view
  function showBars() {
    const HANDLE = 8;                       // half a handle, px: one at the very edge still counts
    const points = scene.regions.flatMap(r => r.points);
    const span = (i, at, length) => {
      let lo = at, hi = at + length;
      for (const p of points) {
        const v = at + p[i] * length;
        if (p[i] < 0 || p[i] > 1) { lo = Math.min(lo, v - HANDLE); hi = Math.max(hi, v + HANDLE); }
      }
      return [lo, hi];
    };
    reach.x = mapReach(...span(0, placed.x, fw), placed.sw);
    reach.y = mapReach(...span(1, placed.y, fh), placed.sh);
    for (const [bar, r, at, len] of [[bars.x, reach.x, "left", "width"], [bars.y, reach.y, "top", "height"]]) {
      if (bar.hidden !== !r) bar.hidden = !r;
      if (r) Object.assign(bar.firstChild.style, {[at]: r.at + 2 + "px", [len]: r.thumb - 4 + "px",
                                                  [at === "left" ? "right" : "bottom"]: "auto"});
    }
  }
  // a scrollbar (axis "x" or "y"): its thumb dragged moves the view; a press on its track pages that
  // way; the wheel over it scrolls it
  function makeBar(axis) {
    const across = axis === "x";
    const bar = el("div", {className: `canvas-scroll ${across ? "h" : "v"}`, hidden: true,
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
      stage.focus({preventScroll: true});
      const r = reach[axis];
      if (e.button !== 0 || !r || press || panning) return;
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
      const r = reach[axis];
      if (r && !press && !panning) moveTo(now() - (e.deltaY || e.deltaX), limits(r));
    }, {passive: false});
    return bar;
  }
  function pick(mid, surface, front) {
    mappingList.select(mid, surface, front).catch(() => { /* stopping */ });
    if (state) draw();
  }
  function update(s) {
    if (!box) build();
    state = s;
    if (s.patches_opened !== patchSeen) { patchSeen = s.patches_opened; views = {}; }     // another patch: fitted
    if (live && !press && !canvasEdit.dragging() && (Date.now() > live.until || shows(s, live))) live = null;
    afterLayout("canvas", () => { if (box.offsetParent !== null) draw(); });   // on screen (a layout read, after render's writes): draw
  }
  const ask = p => p.catch(() => { /* stopping */ });
  function fill() {                         // the Mappings list, rebuilt when it changes
    const rows = mappingList.rows(state), drawn = mappingList.drawn(state), takes = scene.takes;
    const sig = JSON.stringify([rows, drawn, takes]);
    if (sig === listSig) return;
    listSig = sig;
    list.replaceChildren(...rows.map(r => {
      const li = el("li", {className: (r.selected ? "selected" : "") + (drawn.includes(r.id) ? "" : " off"),
                           title: `${r.name}: click to pick it, double-click to edit it`});
      const sw = el("button", {className: "swatch", title: "Its color: pick another from the palette"});
      sw.style.background = r.colour;
      const palette = el("span", {className: "palette", hidden: true});
      palette.append(...CFG.mapping.palette.map(c => {
        const b = el("button", {className: "swatch" + (c === r.colour ? " current" : ""), title: c});
        b.style.background = c;
        b.onclick = () => { palette.hidden = true; ask(mappingList.setColour(r.id, c)); };
        return b;
      }));
      sw.onclick = () => { palette.hidden = !palette.hidden; };
      // the page's view (solo, hide): drawn again at once; the rest go to the host, whose state follows
      const toggle = (text, on, tip, fn) => {
        const b = el("button", {className: "small" + (on ? " on" : ""), textContent: text, title: tip});
        b.onclick = fn;
        return b;
      };
      const view = fn => () => { fn(r.id); listSig = ""; draw(); };
      const param = pid => () => ask(mappingList.flip(state, r.id, pid));
      const controls = el("span", {className: "controls"});
      controls.append(
        toggle("S", r.solo, "Solo: show only this output on the canvas (this page only: not saved)", view(mappingList.solo)),
        toggle("H", r.hidden, "Hide: leave this output off the canvas and out of its shading; its output is untouched (this page only: not saved)",
               view(mappingList.hide)),
        toggle(r.locked ? "🔒" : "🔓", r.locked, r.locked ? "Locked: its regions can't be picked on the canvas. Click to unlock it (saved in the patch)"
               : "Lock it, so its regions can't be picked on the canvas; the Outputs pane and OSC still edit it (saved in the patch)",
               () => ask(mappingList.lock(r.id, !r.locked))),
        el("span", {className: "gap"}),
        Object.assign(toggle("E", r.edit && r.fitted, r.fitted ? "Edit: draw the outlines and handles on its output (its edit parameter)"
                             : "No outlines to edit: it is drawn straight (Fit to a surface is off, in the Outputs pane)",
                             param("edit")), {disabled: !r.fitted}),
        toggle("T", r.test_card, "Test card: show the test card on its output in place of the picture (its test_card parameter)", param("test_card")),
        toggle("B", r.blackout, "Blackout: send black on its output (its blackout parameter)", param("blackout")));
      for (const x of [sw, palette, controls]) {      // a control's click isn't the row's (a pick)
        x.addEventListener("click", e => e.stopPropagation());
        x.ondblclick = e => e.stopPropagation();
      }
      li.append(sw, el("span", {className: "name", textContent: r.name}), el("span", {className: "dim", textContent: r.size}));
      if (takes[r.id]) li.append(el("span", {className: "takes dim", textContent: takes[r.id],
                                             title: "Its surfaces taking another picture aren't drawn here: pick that picture above to see them"}));
      li.append(palette, controls);
      li.onclick = e => { if (e.detail < 2) pick(r.id, null, false); };
      li.ondblclick = () => pick(r.id, null, true);
      return li;
    }));
  }
  function showViewport() {                 // the numbers of the region the arrows nudge (canvasTarget)
    const r = canvasTarget(scene, state), inst = r && state.instances.find(i => i.id === r.mapping);
    viewport.el.hidden = !state.instances.some(i => i.mapping);   // there, if idle, so the stage keeps its height
    viewport.show(r ? {key: `${r.mapping}/${r.surface}`, points: r.points, size: scene.size, output: inst.mapping.size,
                       pixels: r.pixels, why: (inst.mapping.no_one_to_one || {})[r.surface], disabled: r.locked} : null);
  }
  function choose() {                       // the picker's options, rebuilt when they change
    const p = canvasPicker(scene), sig = JSON.stringify(p);
    if (sig === pickerSig) return;
    pickerSig = sig;
    picker.hidden = p.hidden;
    picker.replaceChildren(...p.options.map(o => el("option", {value: o.value, textContent: o.label, selected: o.selected, disabled: o.disabled})));
  }
  function draw() {
    scene = canvasScene(state, mappingList.follow(state), mappingList.drawn(state), chosen);
    if (scene.picture !== chosen) chosen = null;    // no longer wired into a Mapping: the default, from now on
    choose();
    fill();
    const moving = live && scene.regions.find(r => r.mapping === live.mapping && r.surface === live.surface);
    if (moving) for (const [n, x, y] of live.points) moving.points[n - 1] = [x, y];   // a drag: ahead of the host
    showViewport();
    placeFrame();
    svg.setAttribute("width", fw); svg.setAttribute("height", fh);
    svg.setAttribute("viewBox", `0 0 ${fw} ${fh}`);
    svg.innerHTML = canvasSvg(scene, fw, fh);
    showBars();
    const src = scene.picture, inst = src && state.instances.find(i => i.id === src);
    const mappings = state.instances.filter(i => i.mapping).length;
    const n = scene.regions.length, locked = scene.regions.filter(r => r.locked).length;
    says.textContent = !mappings ? "" : `${inst ? inst.name : "No picture"} · ${state.canvas.join(" × ")} · `
      + `${n} viewport${n === 1 ? "" : "s"}${locked ? ` (${locked === n ? "all" : locked} locked)` : ""}`
      + (locked < n ? ": click one to pick its Viewport Out, drag it or its corners to move them, double-click to edit it" : "");
    none.textContent = !mappings ? "No Viewport Out in this patch" : !src ? "Nothing is wired into any Viewport Out"
      : scene.hidden.length === mappings ? "Every Viewport Out is hidden: H in the list shows one again" : "";
    overlap(mappings > 0);
    img.hidden = src !== shown.src;         // none, or another just picked: not the last one's frame under its regions
    if (!src) { shown = {src: null, frame: -1}; return; }
    const f = inst ? inst.thumb_frame : -1;
    if (loading || f < 0 || (src === shown.src && f === shown.frame)) return;
    loading = true;
    const next = new Image();
    next.onload = () => { img.src = next.src; shown = {src, frame: f}; loading = false; img.hidden = scene.picture !== src; };
    next.onerror = () => { loading = false; };
    next.src = `/api/preview/${encodeURIComponent(src)}.png?f=${f}`;
  }
  function overlap(any) {                   // the shading, asked for again when its regions change
    if (!any) { shade.hidden = true; shaded = null; return; }
    const url = canvasOverlapUrl(scene);
    if (!url || url === shaded || shading) return;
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
      if (state && box.offsetParent !== null) draw();     // the regions may have moved meanwhile
    };
    next.onerror = () => { shade.hidden = true; shaded = url; shading = false; };   // none rather than an old one; not again until the regions change
    next.src = url;
  }
  return {update};
})();
