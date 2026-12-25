// ------------------------------------------------------------ the connection: reconnect with backoff, the layout
// (only when it changed) and every value on each connect; a ping every 2 s (and to notice a silent drop)
let ws = null, backoff = 250, online = false, paired = true, pingTimer = 0, aliveAt = 0, retry = 0;
let sockets = 0;                    // how many this page has opened: a test that waited in vain says it
const builder = {hello() {}, heard() {}, drawn() {}, offered() {}, keeps() { return false; }, waits() { return false; }};   // the edit mode's hooks (the builder, below)
const PAGE = Math.random().toString(36).slice(2, 12);     // this page's id: its new socket replaces its old one
const STALE = 6000;                 // ms with no pong: the socket is dead, though the browser may not say so for long
const BUSY = 14000;                 // the same while an edit's answer is due: the host answers no ping until it is done (under SETTLE_WAIT)
// The app was updated while this page stayed open: a tablet keeps a Home Screen page in memory and connects it to the
// new app, where it would run its old scripts. Once per build, so a page that comes back the same doesn't go round
const BUILD = "__BUILD__";
function outdated(build) {
  if (!build || build === BUILD) return false;
  try {
    if (sessionStorage.getItem("lumen.loaded") === build) return false;
    sessionStorage.setItem("lumen.loaded", build);
  } catch (e) { return false; }     // no way to tell a second time: leave the page as it is
  location.reload();
  return true;
}
function arranged(m) { if (m.layout) layout(m.layout); else if (m.update) update(m.update); else if (m.parts) regrouped(m.parts); else moves(m.moves); }
function wsSend(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); }
function send(obj) { wsSend(obj); }
const answers = [];                 // what each sync on this socket asked for (true: every value), in order:
                                    // the host answers each with one "full", in the order asked
function askSync(ids, more) {
  if (!ws || ws.readyState !== 1) return;
  answers.push(ids);
  wsSend(Object.assign({sync: ids}, more));
}
function badge(text) { $("conn").textContent = text; }
function offline(text) {
  online = false; document.body.className = "off"; badge(text);
  $("note").textContent = paired ? "Not connected: reconnecting…" : text;
}
function lost(why) {                // the socket is gone: offline, and a new one after a jittered wait
  clearInterval(pingTimer);
  offline(why);
  const wait = backoff * (0.75 + Math.random() / 2);           // jittered, so two tablets don't knock in step
  backoff = Math.min(backoff * 2, 4000);
  clearTimeout(retry);
  retry = setTimeout(connect, wait);
}
function abandon() {                // give up on the socket now, without waiting for the browser's close
  const me = ws;
  ws = null;
  if (me) { me.onclose = me.onmessage = null; try { me.close(); } catch (e) { /* closed */ } }
}
// The screen as this browser has it, for the host's log: a tablet's own browser can't be asked otherwise why
// the layout leaves part of the screen empty
function tellView() {
  const v = window.visualViewport, s = $("screen").getBoundingClientRect(), r = $("stage").getBoundingClientRect();
  const probe = document.createElement("i");
  probe.style.cssText = "position:fixed;visibility:hidden;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)";
  document.body.append(probe);
  const c = getComputedStyle(probe), inset = [c.paddingTop, c.paddingRight, c.paddingBottom, c.paddingLeft].map(parseFloat);
  probe.remove();
  wsSend({view: {display: [window.screen.width, window.screen.height], window: [innerWidth, innerHeight], seen: v ? [v.width, v.height, v.offsetTop] : [],
    inset, room: [s.left, s.top, s.right, s.bottom], layout: [r.left, r.top, r.right, r.bottom],
    home: [matchMedia("(display-mode: standalone)").matches ? 1 : 0]}});
}
function connect() {
  clearTimeout(retry);
  if (!paired || (ws && ws.readyState <= 1)) return;
  badge("Connecting…");
  ws = new WebSocket(`ws://${location.host}/ws?k=${encodeURIComponent(CODE)}&c=${PAGE}${SEAT ? `&host=${encodeURIComponent(SEAT)}` : ""}`);
  const me = ws;
  sockets++;
  me.onopen = () => {
    backoff = 250; aliveAt = performance.now();
    clearInterval(pingTimer);
    pingTimer = setInterval(() => { if (me.readyState !== 1) return;
      if (performance.now() - aliveAt > (builder.waits() ? BUSY : STALE)) { abandon(); backoff = 250; lost("Offline, reconnecting…"); return; }
      wsSend({ping: performance.now()}); }, 2000);
  };
  me.onmessage = e => {
    const m = JSON.parse(e.data);
    // an edit's answer counts as a pong: those it held up come after it, and it ends the longer wait (BUSY). Values don't:
    // another thread of the host sends them, whether or not it still reads this socket
    if (m.pong !== undefined || m.editing !== undefined) aliveAt = performance.now();
    if (m.pong !== undefined) { const rtt = aliveAt - m.pong;
      badge(`${Math.round(rtt)} ms`); wsSend({rtt, awake: !!lock && !lock.released}); return; }
    if (m.shown !== undefined) { shown(m); return; }
    if (m.editing !== undefined) { builder.heard(m); return; }
    if (m.edit !== undefined) { builder.offered(m.edit); return; }
    if (m.hello) {
      if (outdated(m.hello.page)) return;
      online = true; document.body.className = "on"; badge("Connected");
      builder.hello(m.hello);
      answers.length = 0;
      askSync(true, {have: version, epoch, parts: true});       // it takes {"moves"} and {"parts"}
      setTimeout(tellView, 2000);
      return;
    }
    if ((m.layout || m.update || m.moves || m.parts) && !builder.keeps(m)) { arranged(m); builder.drawn(); }
    if (m.values) heard(m.values, !!m.full);
    if (m.thumbs) thumbsHeard(m.thumbs);
  };
  me.onclose = e => {
    if (me !== ws) return;
    clearInterval(pingTimer);
    if (e.code === 4001) { paired = false; offline("Paired with an old code: scan the QR code in File > Settings again"); return; }
    lost(e.code === 1013 ? "Too many controllers: retrying…" : "Offline, reconnecting…");
  };
}
window.addEventListener("online", () => { backoff = 250; connect(); });

// ---- the iPad (Safari and Chrome): no zoom, no callout, no pull to refresh, the screen kept awake, back from the background
// Screen Wake Lock (#686): wants a touch first, and iPadOS lets it go whenever the page is hidden, so it is
// asked on each touch while not held (once at a time) and on coming back; Home Screen apps have it from iPadOS 18.4
let lock = null, locking = false;
async function awake() {
  if ((lock && !lock.released) || locking || !navigator.wakeLock) return;   // released: its event may come late
  locking = true;
  try { lock = await navigator.wakeLock.request("screen"); lock.onrelease = () => lock = null; }
  catch (e) { /* not offered, or refused: Auto-Lock "Never" keeps it awake (README) */ }
  finally { locking = false; }
}
document.addEventListener("pointerdown", awake, true);
// back from the background: the Host's values win either way. After more than AWAY ms the socket may
// well have died unseen (iPadOS freezes a page in the background and its Wi-Fi may sleep): a fresh one
// at once rather than STALE ms of a dead one (the host closes the old, the same page's, #686)
const AWAY = 3000;
let hiddenAt = null;
function back(fresh) {
  awake();
  if (!paired) return;              // an old code: its note says to scan the QR code again
  backoff = 250;
  if (fresh && ws) { abandon(); offline("Reconnecting…"); }
  if (!ws || ws.readyState > 1) connect(); else if (ws.readyState === 1) askSync(true, {have: version, epoch});
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") { hiddenAt = performance.now(); return; }
  back(hiddenAt !== null && performance.now() - hiddenAt > AWAY);
  hiddenAt = null;
});
window.addEventListener("pageshow", e => { if (e.persisted) back(true); });     // restored from Safari's page cache
for (const t of ["gesturestart", "gesturechange", "contextmenu", "dblclick"]) document.addEventListener(t, e => e.preventDefault(), {passive: false});
// Chrome on the iPad pulls to refresh, and the page scrolls under its toolbar, on a drag that WebKit
// leaves to the browser: nothing on the page scrolls, so no drag is the browser's (controls take
// theirs as pointer events, which a touchmove's preventDefault doesn't cancel)
document.addEventListener("touchmove", e => { if (e.cancelable) e.preventDefault(); }, {passive: false});
