// ---------------------------------------------------------------- boxes on a picture (#974)
// What a press near a box takes, how a drag resizes or moves it, and what its sides snap to. None of
// it knows what the box is: the Outputs window's viewports use it, and a Compositor's layers are to
// (#981). Lengths are px of the picture the box lies on (any unit that is the same across and down).
// A box is [left, top, right, bottom]; a `part` of it is what a drag moves, [across, down], each -1
// for the left or top side, 1 for the right or bottom one, 0 for neither: [1, 0] is the right edge,
// [-1, -1] the top left corner, [0, 0] the whole box.
function insidePolygon(points, [x, y]) {    // even-odd ray casting, any number of points
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
// how far point [x, y] is from the line through `points`, end to end
function farFrom([x, y], points) {
  let far = Infinity;
  for (let i = 1; i < points.length; i++) {
    const [[ax, ay], [bx, by]] = [points[i - 1], points[i]], dx = bx - ax, dy = by - ay;
    const t = Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
    far = Math.min(far, Math.hypot(x - ax - t * dx, y - ay - t * dy));
  }
  return far;
}
function boxOf(points) {
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}
// The part of the shape `points` a press at `p` takes, or null: a corner within `reach`, else an edge
// (the side it runs along, however the shape is turned), else its inside. Within a small one an edge
// reaches in a quarter of the way at most, so its middle can still be taken
function boxPart(points, p, reach) {
  const [l, t, r, b] = boxOf(points), inside = insidePolygon(points, p);
  const near = inside ? Math.min(reach, (r - l) / 4, (b - t) / 4) : reach;
  const side = ([x, y]) => [x < (l + r) / 2 ? -1 : 1, y < (t + b) / 2 ? -1 : 1];
  let best = {far: near, part: inside ? [0, 0] : null};
  for (const q of points) {
    const far = Math.hypot(q[0] - p[0], q[1] - p[1]);
    if (far <= best.far) best = {far, part: side(q), corner: true};
  }
  if (best.corner) return best.part;
  points.forEach((q, i) => {
    const o = points[(i + 1) % points.length], far = farFrom(p, [q, o]);
    if (far > best.far) return;
    const [x, y] = side([(q[0] + o[0]) / 2, (q[1] + o[1]) / 2]);
    best = {far, part: Math.abs(o[1] - q[1]) > Math.abs(o[0] - q[0]) ? [x, 0] : [0, y]};
  });
  return best.part;
}
function boxCursor(part) {                  // the CSS pointer over that part ("": over none)
  if (!part) return "";
  const [x, y] = part;
  return !x && !y ? "move" : !y ? "ew-resize" : !x ? "ns-resize" : x === y ? "nwse-resize" : "nesw-resize";
}
// The lines a dragged box's sides snap to, [[across...], [down...]]: the edges of the frame it lies
// in, [width, height], and those of the other `shapes` (each its points)
function boxLines(shapes, frame) {
  const boxes = shapes.map(boxOf);
  return [0, 1].map(a => [0, frame[a], ...boxes.flatMap(b => [b[a], b[a + 2]])]);
}
function boxNearest(v, lines, reach) {      // the line nearest v, within reach, or null
  const near = lines.reduce((best, line) => (Math.abs(line - v) < Math.abs(best - v) ? line : best), Infinity);
  return Math.abs(near - v) <= reach ? near : null;
}
// `box` with that part of it (an edge or a corner) dragged by [dx, dy]: {box, x, y}, x and y the lines
// its sides landed on across and down (or null). The other sides stay, whole px is where a side goes
// that takes no line, and 1 px is the least that is left. shape: a corner keeps the box this many times
// as wide as high, on that shape's diagonal nearest the pointer, and one side alone takes a line
function boxSized(box, part, by, {shape = null, lines = [[], []], reach = 0} = {}) {
  const out = box.slice(), on = [null, null], moves = [0, 1].filter(a => part[a]);
  const side = a => (part[a] > 0 ? a + 2 : a), held = a => box[part[a] > 0 ? a : a + 2];
  if (!shape || moves.length < 2) {
    for (const a of moves) {
      const v = box[side(a)] + by[a], line = boxNearest(v, lines[a], reach);
      const long = Math.max(1, (((line === null ? Math.round(v) : line) - held(a)) * part[a]));
      out[side(a)] = held(a) + part[a] * long;
      if (out[side(a)] === line) on[a] = line;
    }
    return {box: out, x: on[0], y: on[1]};
  }
  const per = [shape, 1];                   // px across and down for each px of height
  const want = [0, 1].map(a => (box[side(a)] + by[a] - held(a)) * part[a]);
  const least = Math.max(1, 1 / shape);
  let high = Math.max(least, (want[0] * shape + want[1]) / (shape * shape + 1)), near = null;
  const at = (a, h) => held(a) + part[a] * per[a] * h;
  for (const a of [0, 1]) {
    const line = boxNearest(at(a, high), lines[a], reach);
    if (line === null) continue;
    const far = Math.abs(line - at(a, high)), h = (line - held(a)) * part[a] / per[a];
    if (h >= least && (!near || far < near.far)) near = {a, line, far, h};
  }
  if (near) { high = near.h; on[near.a] = near.line; }
  for (const a of [0, 1]) out[side(a)] = near && near.a === a ? near.line : Math.round(at(a, high));
  return {box: out, x: on[0], y: on[1]};
}
// How far `box` goes when all of it is dragged by [dx, dy]: {by, x, y}, whichever of its sides is
// nearest a line landing on it. whole: its top left lands on whole px
function boxMoved(box, by, {lines = [[], []], reach = 0, whole = false} = {}) {
  const out = by.slice(), on = [null, null];
  for (const a of [0, 1]) {
    for (const v of [box[a] + by[a], box[a + 2] + by[a]]) {
      const line = boxNearest(v, lines[a], reach);
      if (line === null || (on[a] !== null && Math.abs(line - v) >= Math.abs(out[a] - by[a]))) continue;
      out[a] = by[a] + line - v;
      on[a] = line;
    }
    if (whole) out[a] = Math.round(box[a] + out[a]) - box[a];
  }
  return {by: out, x: on[0], y: on[1]};
}
// A shape's points as its box goes from `box` to `to`: they keep their places in it, so a slanted one
// stays slanted. A side with no length opens, its corners (top left, then clockwise) to theirs
function boxFit(points, box, to) {
  return points.map((p, n) => [0, 1].map(a => {
    const long = box[a + 2] - box[a], far = a ? n > 1 : n === 1 || n === 2;
    return to[a] + (long > 1e-6 ? (p[a] - box[a]) / long : far ? 1 : 0) * (to[a + 2] - to[a]);
  }));
}
