// ------------------------------------------------------------ the layout: whole, or a node's update
function index(node) {
  byId.set(node.id, node);
  for (const m of node.messages.OSC) {
    if (!m.receive) continue;
    const key = lower(m.address);
    const list = listeners.get(key) || [];
    if (!list.includes(node)) list.push(node);
    listeners.set(key, list);
  }
  for (const c of node.children) index(c);
}
function each(node, fn) { fn(node); for (const c of node.children) each(c, fn); }
function start(nodes) {             // their scripts, init() each, in the tree's order
  for (const n of nodes) attach(n);
  for (const n of nodes) if (n.env && n.env.init) n.env.init();
  updating = [];
  each(root, n => { if (n.env && n.env.update) updating.push(n); });
}
function renewed(raw, parent, old) {        // the node `raw` is, with the values `old`'s had: TouchOSC keeps each control's by its id
  const kept = new Map();
  if (old) each(old, n => kept.set(n.id, n));
  const fresh = new Node(raw, parent);
  each(fresh, n => {
    const node = kept.get(n.id), was = node && node.vals;
    if (was) for (const k in n.vals)            // but a row's step it no longer has (its page was taken back),
      if (k in was && k !== "touch" && !(k === "x" && n.type === "RADIO" && was.x >= n.steps)     // and the text of
          && !(k === "text" && node.text !== n.text)) n.vals[k] = was[k];      // a label that has another now (another patch's)
  });
  return fresh;
}
function layout(l) {
  scripts = l.scripts || [];
  root = renewed(l.root, null, root); version = l.version; epoch = l.epoch; title = l.title || title;
  document.title = title + " · controller";
  [W, H] = l.size || [1024, 768];
  if (stage.firstChild && stage.firstChild.__node) stage.firstChild.remove();    // the builder's overlay stays over it, a drag on it going on
  stage.style.width = W + "px"; stage.style.height = H + "px";
  byId = new Map(); listeners = new Map(); dirty.clear();
  index(root);
  build(root, stage);
  stage.prepend(root.el);
  const all = []; each(root, n => all.push(n));
  start(all);
  fit();
}
function update(u) {
  scripts = u.scripts || [];
  const changed = [];
  for (const raw of u.nodes) {      // a node's own properties and messages; its children come as nodes of their own
    const node = byId.get(raw[0]);
    if (!node) continue;
    node.load(raw, false);
    changed.push(node);
    redraw(node);
  }
  listeners = new Map(); index(root);
  version = u.version;
  start(changed);
}
function regrouped(m) {                 // groups made again, the rest of the layout left as it is
  scripts = m.scripts || [];
  const all = [];
  for (const raw of m.nodes) {
    const old = byId.get(raw[0]), up = old && old.parent;
    if (!up) continue;
    const fresh = renewed(raw, up, old);
    fresh.props.visible = old.props.visible;        // its tab picked or not
    up.children[up.children.indexOf(old)] = fresh;
    build(fresh, up.el);
    old.el.replaceWith(fresh.el);
    each(fresh, n => all.push(n));
  }
  byId = new Map(); listeners = new Map();
  index(root);
  version = m.version;
  start(all);
  const master = root.findByName("master");
  if (master) master.notify("resync");      // the tab rows tell the controls shown their target again
  placeViewersButton();
}
function moves(m) {                 // nodes standing elsewhere, nothing else changed: no script starts again
  for (const [id, x, y] of m.nodes) {
    const node = byId.get(id), f = node && node.props.frame;
    if (!f) continue;
    f.x = x; f.y = y;
    if (node.el) { node.el.style.left = x + "px"; node.el.style.top = y + "px"; }
  }
  version = m.version;
  placeViewersButton();
}
// A tablet's status bar and bottom edge leave less than 4:3, so a layout that kept its shape stood between
// two empty margins: on a touch screen it widens into them, up to WIDEN (more would show in its words).
// Never under a mouse: the builder, which only a computer has, measures by one scale
const WIDEN = 1.15, tablet = window.matchMedia("(pointer: coarse)");
// From the Home Screen, iPadOS 26 makes the page shorter than the screen by the status bar it lies under, and
// leaves that strip empty at the bottom, where no page can draw (WebKit bug 313800; the maintainer's iPad: 778 of
// 810). The strip keeps the controls clear of the edge's gesture, so EDGE (web_controller.html's --edge) gives way to it
const EDGE = 20;
let strip = 0;                      // how much of that the screen has now
// The layout keeps its own lowest CLEAR units empty for the same reason (touchosc_export.py's): over such a strip they
// go below the page, unless a control of an edited page stands there (a menu's close button, all across, may)
const CLEAR = 20;
function used() {
  if (strip < EDGE || !root) return H;
  let low = H - CLEAR;
  const under = (n, y) => { for (const c of n.children) { const top = y + c.frame.y;
    if (c.interactive && c.type !== "GROUP" && c.frame.w < W) low = Math.max(low, top + c.frame.h);
    under(c, top); } };
  under(root, 0);
  return Math.min(H, low);
}
function clearOfTheEdge() {
  const lies = innerWidth > innerHeight, sides = [screen.width, screen.height].sort((a, b) => a - b);    // iPadOS gives them upright
  const home = navigator.standalone || window.matchMedia("(display-mode: standalone)").matches;
  strip = home && innerWidth === sides[lies ? 1 : 0] ? Math.max(0, sides[lies ? 0 : 1] - innerHeight) : 0;
  if (tablet.matches) document.documentElement.style.setProperty("--edge", Math.max(0, EDGE - strip) + "px");
  else document.documentElement.style.removeProperty("--edge");
}
function fit() {
  clearOfTheEdge();
  // Chrome on the iPad (scoobiekw/MagicLumenSynth#711): its toolbar shows and hides over the page, so the
  // layout is scaled to what is seen (the visual viewport), never to the screen behind the toolbar
  if (window.scrollX || window.scrollY) window.scrollTo(0, 0);
  const s = $("screen"), v = window.visualViewport, r = s.getBoundingClientRect();
  let w = s.clientWidth, h = s.clientHeight;
  if (v) { w = Math.min(w, v.offsetLeft + v.width - r.left); h = Math.min(h, v.offsetTop + v.height - r.top); }
  w = Math.max(1, w); h = Math.max(1, h);
  const tall = used(), k = Math.min(w / W, h / tall);
  const kx = tablet.matches ? Math.min(w / W, k * WIDEN) : k;
  stage.style.transform = `translate(${(w - W * kx) / 2}px,${(h - tall * k) / 2}px) scale(${kx},${k})`;
  placeViewersButton();
}
// The Viewers button sits in the margin right of the layout; where there is none (a 4:3 iPad, the layout
// fills the width) it moves left along the top into the first gap between the layout's controls (left of
// Setup, on the instrument), centred on the control it passed, so it never covers a control
function placeViewersButton() {
  const b = $("vbtn");
  b.style.right = b.style.top = "";
  const r = b.getBoundingClientRect(), vw = window.innerWidth;
  const controls = [...stage.querySelectorAll(".n.i")].map(el => el.getBoundingClientRect())
    .filter(e => e.width && e.height && e.top < r.bottom && r.top < e.bottom);
  let right = r.right, passed = null;
  for (let moved = true; moved;) {
    moved = false;
    for (const e of controls) if (e.left < right && right - r.width < e.right) { right = e.left - 8; passed = e; moved = true; }
  }
  if (!passed) return;                                              // nothing under it: as the stylesheet has it
  if (right - r.width < 0) return;                                  // no gap anywhere along the top
  b.style.right = `${vw - right}px`;
  const top = passed.top + (passed.height - r.height) / 2;
  if (!controls.some(e => e.left < right && right - r.width < e.right && e.top < top + r.height && top < e.bottom))
    b.style.top = `${Math.max(0, top)}px`;
}
// A rotation on the iPad fires resize while the sizes are still the old orientation's, and nothing after
// it: fit again once the rotation has settled, or the layout stays scaled for the other way round
let refits = [];
function refit() {
  fit();
  requestAnimationFrame(fit);
  for (const t of refits) clearTimeout(t);
  refits = [150, 400, 1000].map(ms => setTimeout(fit, ms));
}
window.addEventListener("resize", refit);
window.addEventListener("orientationchange", refit);
if (screen.orientation) screen.orientation.addEventListener("change", refit);
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", refit);
  window.visualViewport.addEventListener("scroll", fit);
}
