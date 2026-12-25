// ------------------------------------------------------------ touch: as TouchOSC's controls take it
// A fader's handle, in the layout's units along its travel: draw.js draws it, and stops it at the track's ends
function handle(node) {
  const {w, h} = node.frame, vertical = (node.props.orientation ?? 0) % 2 === 0;
  return node.props.cursor !== false ? Math.min((vertical ? w : h) * 1.15, (vertical ? h : w) / 3) : 0;
}
// Where a touch `u` along a fader (0..1) puts it: its handle's middle under the finger, so half a handle at each
// end is full 0 and full 1, which a short fader hardly reached. Not the crossfader, whose ends the Mixer itself
// widens (mixer.frag's LANDING), nor a wheel, which is dragged by how far, not to where
function reaches(node, u) {
  if (node.turned !== undefined || node.messages.OSC.some(m => m.address.endsWith("/crossfade/norm"))) return u;
  const {w, h} = node.frame, long = (node.props.orientation ?? 0) % 2 === 0 ? h : w, end = long > 0 ? handle(node) / long / 2 : 0;
  return Math.max(0, Math.min(1, (u - end) / (1 - 2 * end)));
}
function touchable(node) {
  const el = node.el;
  let id = null;
  const at = e => {                 // the touch, 0..1 across the control's frame
    const r = el.getBoundingClientRect();
    return [(e.clientX - r.left) / Math.max(1, r.width), (e.clientY - r.top) / Math.max(1, r.height)];
  };
  const play = (e, first) => {
    const [u, w] = at(e), p = node.props;
    if (node.type === "FADER") {
      const o = p.orientation ?? 0;
      node.set("x", reaches(node, o === 0 ? 1 - w : o === 1 ? u : o === 2 ? w : 1 - u), "touch");
    } else if (node.type === "XY") {
      if (!p.lockX) node.set("x", u, "touch");
      if (!p.lockY) node.set("y", 1 - w, "touch");
    } else if (node.type === "RADIO") {
      const n = Math.max(1, node.steps), o = p.orientation ?? 1;
      let k = Math.floor((o === 1 || o === 3 ? u : w) * n);
      if (o === 2 || o === 3) k = n - 1 - k;
      node.set("x", Math.max(0, Math.min(n - 1, k)), "touch");
    } else if (node.type === "BUTTON" && first) {
      const t = p.buttonType ?? 0;
      if (t === 0) node.set("x", 1, "touch");
      else if (t === 2) node.set("x", (node.vals.x || 0) > 0 ? 0 : 1, "touch");
    }
  };
  el.addEventListener("pointerdown", e => {
    if (id !== null || !node.interactive) return;
    id = e.pointerId;
    try { el.setPointerCapture(id); } catch (err) { /* gone already */ }
    node.set("touch", true, "touch");
    play(e, true);
    e.preventDefault();
  });
  el.addEventListener("pointermove", e => { if (e.pointerId === id && node.type !== "BUTTON") play(e, false); });
  const up = e => {
    if (e.pointerId !== id) return;
    id = null;
    if (node.type === "BUTTON") {
      const t = node.props.buttonType ?? 0;
      if (t === 0) node.set("x", 0, "touch");
      else if (t === 1) node.set("x", (node.vals.x || 0) > 0 ? 0 : 1, "touch");
    }
    node.set("touch", false, "touch");
    settle(node);
    if (node.plays) settle(node.plays);         // the control its script plays (scripts.js's plays)
  };
  el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up); el.addEventListener("lostpointercapture", up);
}
