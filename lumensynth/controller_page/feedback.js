// ------------------------------------------------------------ the host's feedback
// a finger on a control that listens there, or on one whose script plays it (scripts.js's plays: a zoom rocker's button)
const held = n => n.vals.touch || (!!n.players && [...n.players].some(p => p.vals.touch));
function touched(k) { const l = listeners.get(k); return !!l && l.some(held); }
// After a release, the host's own value of the control's instances (a full sync of them), asked
// once the hand's last value is sent: the host applies a page's messages in order, so its answer
// comes after them. Until it does, no other feedback of those instances is shown: a late echo of
// an earlier value (Wi-Fi holds them back) would move the control back, then forward (#686).
// The socket keeps order and the host sends what it read before the answer ahead of it, so
// whatever comes before the answer is stale, however long Wi-Fi held it: no short timer decides.
// Going offline forgets the wait, and a reconnect's full sync settles every control.
const settling = new Map();         // owner id -> when the host's answer stops being waited for
const asking = new Set();           // owner ids to ask for after the next send
const SETTLE_WAIT = 15000;          // ms: a last resort; a silent socket is given up after STALE or BUSY ms first
function owner(k) { const parts = k.split("/"); return parts.length >= 4 && parts[1] === "lumensynth" ? parts[2] : null; }
function settle(node) {
  for (const m of node.messages.OSC) {
    const id = owner(lower(m.address || ""));
    if (id === null) continue;
    settling.set(id, getMillis() + SETTLE_WAIT);
    asking.add(id);
  }
}
window.__lumen.touched = touched; window.__lumen.settle = settle;
function heard(vals, full) {
  const now = getMillis();
  if (full) {                                                        // the host's answer: settled
    const asked = answers.shift();
    if (asked === true) settling.clear();
    else if (asked) for (const id of asked) settling.delete(lower(id));
    else for (const a in vals) settling.delete(owner(lower(a)));
  }
  let rerouted = false;
  for (const a in vals) {
    const k = lower(a), t = sentAt.get(k);
    const v0 = (vals[a] || [])[0];                                   // the host's value, whoever sent it (#788)
    if (lastHeard.get(k) !== v0) { lastHeard.set(k, v0); if (followed.has(k)) rerouted = true; }
    if (touched(k)) continue;                                        // a finger on it: the hand wins, as in TouchOSC
    if (!full && t !== undefined && now - t < QUIET) continue;       // a late echo of what the hand sent
    if (!full && settling.has(owner(k))) {                           // released, the host's answer still to come
      if (now < settling.get(owner(k))) continue;
      settling.delete(owner(k));
    }
    receive(a, vals[a]);
  }
  if (rerouted) repictureAll();
}
