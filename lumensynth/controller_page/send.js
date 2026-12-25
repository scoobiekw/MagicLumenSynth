// ------------------------------------------------------------ sending: in order, a continuous value coalesced
// with its own last one per animation frame; nothing while offline
let queue = [];                     // [[address, args]]
const pending = new Map();          // address -> its entry in queue, while a later value may replace it
const sentAt = new Map();           // lower-case address -> when this page last sent it (QUIET)
function put(address, args, continuous) {
  const entry = pending.get(address);
  if (continuous && entry) { entry[1] = args; return; }
  const e = [address, args];
  queue.push(e);
  if (continuous) pending.set(address, e); else pending.delete(address);
}
function sendOSC(address, ...args) {
  if (lower(address) === SYNC) { askSync(args.length ? args.map(String) : true); return; }
  if (address.endsWith("/reset")) {                     // the host's feedback moves the control: show it
    const base = lower(address.slice(0, -6));
    sentAt.delete(base); sentAt.delete(base + "/norm");
  }
  put(address, args, false);
}
// A latency probe, at most every PROBE_EVERY ms: a batch carries "t", when the touch that sent it
// came; the host answers once the frame it landed in has gone to Output ("shown", web_controller.py)
const PROBE_EVERY = 500;
let touchAt = null, probe = null, probedAt = -Infinity;
document.addEventListener("pointerdown", e => { if (touchAt === null) touchAt = e.timeStamp; }, true);
document.addEventListener("pointermove", e => { if (touchAt === null && e.buttons) touchAt = e.timeStamp; }, true);
function shown(m) {                 // the probe's answer: touch to Output, the network's way back taken off
  if (!probe || probe.t !== m.shown) return;
  const now = getMillis(), net = Math.max(0, now - probe.sent - m.wait);
  wsSend({touch: (probe.sent - probe.t) + net / 2 + m.wait, spent: [probe.sent - probe.t, net, m.wait]});     // in this page, there and back, in the app
  probe = null;
}
function flush() {
  if (online && queue.length) {
    const out = queue; queue = []; pending.clear();
    const now = getMillis();
    for (const [a] of out) if (!a.endsWith("/reset")) sentAt.set(lower(a), now);
    if (touchAt !== null && touchAt <= now && now - probedAt >= PROBE_EVERY) {
      probe = {t: touchAt, sent: now}; probedAt = now;
      send({osc: out, t: touchAt});
    } else send({osc: out});
  } else if (!online) { queue = []; pending.clear(); asking.clear(); settling.clear(); }
  touchAt = null;
  if (online && asking.size) { askSync([...asking]); asking.clear(); }
  for (const n of updating) n.env.update();
  for (const n of dirty) draw(n);
  dirty.clear();
  requestAnimationFrame(flush);
}
requestAnimationFrame(flush);
