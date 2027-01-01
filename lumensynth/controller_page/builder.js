// ------------------------------------------------------------ the builder: the page's edit mode
// (layout_builder.py, scoobiekw/MagicLumenSynth#688). The host does every edit: this draws a box over each widget of the
// patch's Layout document that the layout shows now, takes a drag as a move or a resize on the document's grid, and
// asks ({"edit"}); the layout as the edit left it comes back as any layout change does, then the builder's state
// ({"editing"}). What an edit does to where widgets stand is shown at once, over the layout as served (pending). Arrange: touches select and move widgets. Play: they play the layout, to change page or tab.
{
const bar = $("ebar"), ebtn = $("ebtn"), toast = $("etoast"), addPane = $("eadd"), menu = $("emenu"), what = $("ewhat");
const ov = Object.assign(document.createElement("div"), {id: "eov"});
const HANDLE = 16, SLOP = 3;            // canvas px: a corner handle's reach, and how far a touch moves before it drags
let state = null, on = false, playing = false, sel = null, drag = null, items = [], here = null, held = [], addedFrom = null;
// The edits asked whose answers haven't come, oldest first; one is with the host at a time ("n" set: its number), the rest
// wait. One with `id` shows at once: `from`, `to` the frames a move or resize is from and to, `gone` a removal.
let pending = [], numbers = 0, since = 0;       // since: the number of the last start or stop; an answer to one before it is nothing to this page now
let doubt = false;                      // an edit was given up with no answer: the page says it may not have been made
let kept = [];                          // the layout an answer brings, held until the state that goes with it comes
let remade = false;                     // a layout or an update drew controls again since the last answer
let has = {modules: [], wholes: [], follows: {}};   // what the patch has to bind and to add whole: sent as it changes, not with every state
// the Library (below): whether it is open, and what it shows: the way down to its level (keys), the search, the type, only what is on no page
const library = {level: [], find: "", type: "", unplaced: false};
let shelved = false, picking = null;    // picking: the same while it is picked in for Edit…, with which parameters may be and what to do with the one picked
let only = false;                       // an edit is one to the tab shown alone, not to every tab that shares the widget
let visit = null;                       // what to show once the edit asked has made it: {had: the ids there were, tabsOf: the page a tab was added to, or null for a page, or page: the one to show}
let wanted = false;                     // this page asked to edit, and hasn't asked to stop
let asking = false;                     // it asked to edit, and no answer has come: one lost with its socket is asked for again
const grid = () => state.grid;
const snap = v => Math.round(v / grid()) * grid();
function ask(edit, shows) {
  if (typeof edit === "string") { pending = []; turnTo(edit); return; }
  const last = pending[pending.length - 1];
  if (last && !last.n && shows && shows.to && last.to && last.id === shows.id && last.edit.only === edit.only) {   // still waiting: where it ends up
    last.to = shows.to; last.edit = edit;
    if (last.to.every((v, k) => v === last.from[k])) pending.pop();         // back where it was: nothing to ask
  } else pending.push({edit, ...shows, visits: !!visit && !pending.some(p => p.visits), adds: edit.do === "add" || edit.do === "copy"});
  next();
  render();
}
function turnTo(edit) { wanted = asking = edit !== "end"; since = ++numbers; wsSend({edit, n: since}); }     // begin, take or end
// The oldest edit, to the host, once this page has the turn on this socket. One whose answer went with its socket (`lost`)
// goes again with the number it had, by which the host knows whether it made it (WebController._once)
function next() {
  const p = pending[0];
  if (!p || p.n && !p.lost || asking || !online) return;
  p.n = p.n || ++numbers; p.lost = false;
  wsSend({edit: p.edit, n: p.n});
}
const DOUBT = "Your last edit may not have been made";
// where a canvas point of the layout as served shows, for a widget: through each edit pending (and the drag) of it or a card it is in
function shownBy(it) {
  let map = null;
  for (const p of drag && drag.to ? [...pending, {id: drag.id, from: drag.from, to: drag.to}] : pending) {
    if (!p.to) continue;
    let up = it;
    while (up && up.id !== p.id) up = up.parent;
    if (!up) continue;
    const [x, y, w, h] = p.from, [tx, ty, tw, th] = p.to, sx = tw / (w || 1), sy = th / (h || 1), m = map || [0, 0, 1, 1];
    map = [tx + (m[0] - x) * sx, ty + (m[1] - y) * sy, m[2] * sx, m[3] * sy];
  }
  return map;
}
const gone = it => { for (let up = it; up; up = up.parent) if (pending.some(p => p.gone && p.id === up.id)) return true; return false; };
function say(text, take) {              // take: another page has the turn at editing, so with a button that takes it
  toast.textContent = text; toast.classList.add("on");
  if (take) toast.append(Object.assign(document.createElement("button"), {type: "button", id: "etake", textContent: "Take over",
    onclick: () => { toast.classList.remove("on"); ask("take"); }}));
  clearTimeout(say.timer); say.timer = setTimeout(() => toast.classList.remove("on"), take ? 15000 : 5000);
}
// every widget of the document: its frame on the canvas, the tabs that show it (null: every tab), its page, its container
let listedOf = null, listed_ = [];
function widgets() {
  if (listedOf === state.doc) return listed_;
  const out = [];
  for (const page of state.doc.pages) {
    if (page.hidden) continue;
    const walk = (list, ox, oy, tabs, parent) => {
      for (const w of list) {
        const [x, y, width, height] = w.frame;
        let own = w.tabs || tabs;
        for (const a of Object.values(w.bind || {})) if (typeof a === "object") own = (own || page.tabs.map(t => t.id)).filter(t => t in a);   // an address for some tabs: shown on those
        const it = {w, page, id: w.id, served: [x + ox, y + oy, width, height], tabs: own, parent, kids: [],
          get frame() { const m = shownBy(this), f = this.served;
            return m ? [m[0] + f[0] * m[2], m[1] + f[1] * m[3], f[2] * m[2], f[3] * m[3]].map(Math.round) : f; }};
        out.push(it);
        if (parent) parent.kids.push(it);
        if (w.kind === "container") walk(w.widgets || [], x + ox, y + oy, own, it);
      }
    };
    walk(page.widgets || [], 0, 0, null, null);
  }
  listedOf = state.doc; listed_ = out;
  return out;
}
const drawn = it => (state.nodes[it.id] || []).map(id => byId.get(id)).filter(n => n && n.el && n.el.getClientRects().length);
const control = it => byId.get((state.nodes[it.id] || [])[0]);
const showing = it => drawn(it).length > 0;
function onCanvas(el) {
  const s = stage.getBoundingClientRect(), k = s.width / W || 1, r = el.getBoundingClientRect();
  return [(r.left - s.left) / k, (r.top - s.top) / k, r.width / k, r.height / k].map(Math.round);
}
// where a widget stands now: the document's frame, but for a Source panel control, which stands where its output's routing puts it
// (all its controls: a wheel and the bar beside it)
const PLAYED = new Set(["FADER", "XY", "RADIO", "BUTTON"]);
function frameOf(it) {
  const parts = it.w.settings && it.w.settings.inputs ? drawn(it) : [];
  if (!parts.length) return it.frame;
  const controls = parts.filter(n => PLAYED.has(n.type));
  const at = (controls.length ? controls : parts.slice(0, 1)).map(n => onCanvas(n.el));
  const x = Math.min(...at.map(f => f[0])), y = Math.min(...at.map(f => f[1]));
  return [x, y, Math.max(...at.map(f => f[0] + f[2])) - x, Math.max(...at.map(f => f[1] + f[3])) - y];
}
function barTab(tabs) {                 // of a page whose tabs are the top bar's tiles (a Source panel): the one its hidden row, "master", has picked
  const master = root && root.children.find(n => n.name === "master");
  const [, t, n] = master ? ((master.tag || "").split(" ")[Math.round(master.vals.x) + 1] || "").split(":") : [];
  return +n === tabs.length ? tabs[t - 1] || null : null;
}
function where() {                      // the page, and the tab if one is known, that the layout shows now
  const count = new Map();
  for (const it of items) count.set(it.page, (count.get(it.page) || 0) + 1);
  const page = [...count].sort((a, b) => b[1] - a[1]).map(e => e[0])[0] || (on && state && state.doc.pages.find(p => {      // none on it: an empty page's group
    const n = state.pages[p.id] && byId.get(state.pages[p.id].node);
    return n && n.el && n.el.getClientRects().length; })) || null;
  const all = (page && page.tabs) || [];
  // the page's tab row says which: its picked step; without one, the one tab every widget shown is on
  const row = items.find(it => it.page === page && it.w.kind === "tab_row" && it.w.settings && it.w.settings.tabs);
  let tabs = null;
  for (const it of items) if (it.page === page && it.tabs) tabs = tabs ? tabs.filter(t => it.tabs.includes(t)) : it.tabs.slice();
  const tab = row && control(row) ? all.find(t => t.id === row.w.settings.tabs[Math.round(control(row).vals.x)]) || null
            : tabs && tabs.length === 1 ? all.find(t => t.id === tabs[0]) || null
            : page && page.menu !== "perform" ? barTab(all) : null;
  return {page, tab};
}
// a warning in the widgets' names, not their ids
const told = w => w.widgets.reduce((text, id) => text.split(`"${id}"`).join(state.names[id] || id), w.text);
// the warnings to show now: the page's, and the whole layout's (no page: over the node budget)
const warnedHere = () => state.warnings.filter(w => w.page === null || (!!here.page && w.page === here.page.id));
const editedHere = () => !!here.page && (here.page.ownership === "edited" || (here.tab ? (here.tab.ownership || here.page.ownership) === "edited"
  : (here.page.tabs || []).some(t => t.ownership === "edited")));
function release() { for (const el of held) el.style.transform = el.style.visibility = ""; held = []; }
function hold() {                       // the controls as the edits pending, and the drag, will leave them
  release();
  if (!on || !state || !(pending.length || drag && drag.to)) return;
  for (const it of widgets()) {
    const m = shownBy(it), hide = gone(it);
    if (!m && !hide) continue;
    for (const id of state.nodes[it.id] || []) {
      const n = byId.get(id);
      if (!n || !n.el || held.includes(n.el)) continue;
      if (hide) n.el.style.visibility = "hidden";
      else {
        let x = 0, y = 0, inside = false;
        for (let up = n; up; up = up.parent) { const f = up.props.frame; if (f) { x += f.x; y += f.y; } if (up !== n && held.includes(up.el)) inside = true; }
        if (inside) continue;           // it rides along in the one that moves
        n.el.style.transformOrigin = "0 0";
        n.el.style.transform = `translate(${m[0] + x * m[2] - x}px,${m[1] + y * m[3] - y}px)` + (n.type === "LABEL" ? "" : ` scale(${m[2]},${m[3]})`);
      }
      held.push(n.el);
    }
  }
}
function render() {
  ov.textContent = "";
  hold();
  ov.classList.toggle("play", playing);
  items = on && state ? widgets().filter(it => showing(it) && !gone(it)) : [];
  here = where();
  if (here.tab) items = items.filter(it => it.page !== here.page || !it.tabs || it.tabs.includes(here.tab.id));    // of a widget's parts, the one this tab shows
  if (sel && !(on && state && state.names[sel] !== undefined)) sel = null;    // kept while the document has it, shown or not
  const amber = new Set(on && state ? state.warnings.flatMap(w => w.widgets) : []);
  if (!playing) for (const it of items) {
    const [x, y, w, h] = frameOf(it);
    const box = Object.assign(document.createElement("div"), {className: "eb" + (it.w.kind === "container" ? " c" : "")
      + (state.unbound[it.id] ? " u" : "") + (amber.has(it.id) ? " w" : "") + (it.id === sel ? " s" : "")});
    box.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h}px`;
    if (it.id === sel) for (const [l, t] of [[0, 0], [100, 0], [0, 100], [100, 100]])
      box.append(Object.assign(document.createElement("div"), {className: "eh", style: `left:${l}%;top:${t}%`}));
    it.box = box;
    ov.append(box);
  }
  if (!on || !state) return;
  const it = items.find(i => i.id === sel), mine = it ? state.warnings.filter(w => w.widgets.includes(it.id)) : [];
  const f = it ? frameOf(it) : null;
  what.textContent = playing ? "Play: change page or tab, then Arrange"
    : it ? `${state.names[it.id] || it.w.kind}${state.unbound[it.id] ? ` · unbound, was ${state.unbound[it.id]}` : ""} · ${f[0]}, ${f[1]} · ${f[2]} × ${f[3]}` + (mine.length ? ` · ⚠ ${told(mine[0])}` : "")
    : here.page ? `${here.page.title}${here.tab && here.tab.label ? " · " + here.tab.label : ""}: ${editedHere() ? "edited" : "generated"}` : "";
  what.title = what.textContent;
  $("earrange").classList.toggle("on", !playing); $("eplay").classList.toggle("on", playing);
  for (const [id, step] of [["eundo", state.undo], ["eredo", state.redo]]) { $(id).disabled = !step; $(id).title = step || ""; }
  $("edelete").disabled = !it || playing;
  $("ecopy").disabled = !it || playing || it.w.kind === "tab_row";
  $("eturn").disabled = !it || playing || !state.turns.includes(it.w.kind);
  $("ekind").disabled = !it || playing || !(state.forms[it.id] || []).length;
  $("eedit").disabled = !it || playing || !(state.can[it.id] || []).length && !((it.page.tabs || []).length > 1 && it.w.kind !== "tab_row");
  const tab = here.tab && (here.page.tabs || []).length > 1;
  $("eonly").disabled = playing || !tab;
  $("eonly").classList.toggle("on", !!(only && tab));
  $("eonly").textContent = only && tab ? "This tab" : "All tabs";
  const left = here.page ? tray(here.page).length : 0;
  $("eaddb").textContent = left ? `Library (${left})` : "Library";
  $("eaddb").title = left ? `${left} of the patch's controls would be on this page, had it not been edited` : "";
  $("eaddb").disabled = !here.page;
  $("epages").disabled = playing || !here.page;
  $("eregen").disabled = playing || !here.page || !here.page.source || !editedHere();
  const warned = warnedHere().length, cant = state.notes.length;
  $("ewarn").textContent = warned + cant ? `⚠ ${warned + cant}` : "";
  $("ewarn").style.display = warned + cant ? "" : "none";
  $("eaddb").classList.toggle("on", shelved);
  if (shelf() && !lift && places() !== listed) drawLibrary();
}
const alone = () => only && here.tab && here.page.tabs.length > 1 ? {only: here.tab.id} : {};
const to = it => ({page: it.page.id, id: it.id, ...alone()});           // the widget an edit is to, and on which tab if on one alone
const later = then => requestAnimationFrame(() => requestAnimationFrame(() => { render(); if (then) then(); }));   // once the layout's scripts have run and it is drawn
function refill() {                     // an open list, as the state is now
  if (!on || !state || !menu.classList.contains("open")) return;
  if (menu.filled === fillEdit) { if (sel) fillEdit(); else closePanes(); }
  if (menu.filled === fillPages) { if (here.page) fillPages(); else closePanes(); }
}
function select(id) { sel = id; toPage(); closePanes(); render(); }
function toPage() { if (addPane.contains(document.activeElement)) document.activeElement.blur(); }      // the keys are the page's again, not the search's
function closePanes() { menu.classList.remove("open"); if (picking) { picking = null; showLibrary(); } }     // the Library stays

// ---- a drag: a move by the widget's body, a resize by a corner of the one selected
function at(e) { const s = stage.getBoundingClientRect(), k = s.width / W || 1; return [(e.clientX - s.left) / k, (e.clientY - s.top) / k]; }
function under([px, py]) {              // the smallest widget there: a control before the card it is on
  let best = null;
  for (const it of items) {
    const [x, y, w, h] = frameOf(it);
    if (px >= x && px <= x + w && py >= y && py <= y + h && (!best || w * h < best.area)) best = {it, area: w * h};
  }
  return best && best.it;
}
function corner(it, [px, py]) {
  const [x, y, w, h] = frameOf(it);
  for (const [name, cx, cy] of [["nw", x, y], ["ne", x + w, y], ["sw", x, y + h], ["se", x + w, y + h]])
    if (Math.abs(px - cx) <= HANDLE && Math.abs(py - cy) <= HANDLE) return name;
  return null;
}
function dragged(d, [px, py]) {
  const [x, y, w, h] = d.from, dx = px - d.start[0], dy = py - d.start[1], g = grid();
  if (d.mode === "move") return [snap(x + dx), snap(y + dy), w, h];
  let left = x, top = y, right = x + w, bottom = y + h;
  if (d.mode[1] === "w") left = Math.min(snap(x + dx), right - g); else right = Math.max(snap(right + dx), left + g);
  if (d.mode[0] === "n") top = Math.min(snap(y + dy), bottom - g); else bottom = Math.max(snap(bottom + dy), top + g);
  return [left, top, right - left, bottom - top];
}
function preview() {
  hold();
  for (const it of items) if (shownBy(it) && it.box) {
    const [x, y, w, h] = it.id === drag.id ? drag.to : frameOf(it);
    it.box.style.left = `${x}px`; it.box.style.top = `${y}px`; it.box.style.width = `${w}px`; it.box.style.height = `${h}px`;
  }
}
ov.addEventListener("pointerdown", e => {
  if (drag || playing || !state) return;
  e.preventDefault();
  const p = at(e), cur = items.find(i => i.id === sel);
  let mode = cur ? corner(cur, p) : null;
  if (!mode) {
    const hit = under(p);
    select(hit ? hit.id : null);
    if (!hit) return;
    mode = "move";
  }
  const it = items.find(i => i.id === sel);
  drag = {pointer: e.pointerId, mode, start: p, from: frameOf(it).slice(), to: null, id: it.id, target: to(it)};
  ov.setPointerCapture(e.pointerId);
});
ov.addEventListener("pointermove", e => {
  if (!drag || e.pointerId !== drag.pointer) return;
  const p = at(e);
  if (!drag.to && Math.hypot(p[0] - drag.start[0], p[1] - drag.start[1]) < SLOP) return;
  drag.to = dragged(drag, p);
  preview();
});
function drop(e, cancelled) {
  if (!drag || e.pointerId !== drag.pointer) return;
  const d = drag;
  drag = null;
  if (cancelled || !d.to || d.to.every((v, k) => v === d.from[k])) { render(); return; }
  ask({do: "move", ...d.target, frame: d.to}, d);
}
ov.addEventListener("pointerup", e => drop(e, false));
ov.addEventListener("pointercancel", e => drop(e, true));
ov.addEventListener("lostpointercapture", e => drop(e, true));   // after a pointerup this finds no drag; alone, the drag is over

// ---- the bar
function enter() {
  on = true; playing = false; sel = null;
  document.documentElement.classList.add("editing");
  stage.append(ov);
  room();
}
function room() {                       // the bar's height, for the stylesheet: it takes a second row where it doesn't fit
  const root = document.documentElement.style, to = `${bar.offsetHeight}px`;
  if (!on || root.getPropertyValue("--ebar") === to) return;
  root.setProperty("--ebar", to);
  if (shelf()) fit();
}
new ResizeObserver(room).observe(bar);
function leave() {
  on = false; state = null; sel = null; drag = null; pending = []; wanted = false; listedOf = null;
  settle();
  release(); shelved = false; closePanes(); showLibrary();
  document.documentElement.classList.remove("editing");
  ov.remove();
}
function remove() {
  const it = items.find(i => i.id === sel);
  if (!it) return;
  sel = null;
  ask({do: "remove", ...to(it)}, alone().only ? undefined : {id: it.id, gone: true});
}
function copy() {                       // another of the control selected, or of the card with what it holds
  const it = items.find(i => i.id === sel);
  if (!it) return;
  addedFrom = new Set(widgets().map(i => i.id));
  ask({do: "copy", ...to(it)});
}
function turn() {                       // a fader's or a tab row's direction: the other
  const it = items.find(i => i.id === sel);
  if (it) ask({do: "turn", ...to(it)});
}
function nudge(dx, dy) {
  const it = items.find(i => i.id === sel);
  if (!it) return;
  const [x, y, w, h] = frameOf(it), [cw, ch] = state.doc.canvas;
  const at = [Math.max(0, Math.min(x + dx, cw - w)), Math.max(0, Math.min(y + dy, ch - h))];     // kept on the canvas
  if (at[0] !== x || at[1] !== y) ask({do: "move", ...to(it), frame: [...at, w, h]}, {id: it.id, from: [x, y, w, h], to: [...at, w, h]});
}
function pane(fill) {                    // open the menu with what `fill` lists, or close it when it shows that already
  const again = menu.classList.contains("open") && menu.filled === fill;
  closePanes();
  if (!again) { fill(); menu.filled = fill; menu.classList.add("open"); }
}
function choice(into, text, act, small) {
  const b = Object.assign(document.createElement("button"), {type: "button", textContent: text});
  if (small) b.append(document.createElement("br"), Object.assign(document.createElement("small"), {textContent: small}));
  if (act) b.addEventListener("click", () => { closePanes(); act(); }); else b.disabled = true;
  into.append(b);
  return b;
}
function fillRegenerate() {
  menu.textContent = "";
  menu.append(Object.assign(document.createElement("p"), {textContent: "As the app generates it: what was edited there is thrown away (Undo brings it back)."}));
  const {page, tab} = here;
  if (tab && (tab.ownership || page.ownership) === "edited")
    choice(menu, `This tab: ${tab.label || tab.id}`, () => ask({do: "regenerate", page: page.id, tab: tab.id}));
  if ((page.tabs || []).length && page.ownership === "edited")
    choice(menu, "What every tab shows", () => ask({do: "regenerate", page: page.id, tab: null, own: true}));
  choice(menu, `The whole page: ${page.title}`, () => ask({do: "regenerate", page: page.id, tab: null}));
}
function fillKind() {                   // what the selected control can become and still play the same thing
  menu.textContent = "";
  const it = items.find(i => i.id === sel);
  if (!it) return;
  menu.append(Object.assign(document.createElement("p"), {textContent: `${state.names[it.id] || it.w.kind}, as:`}));
  for (const form of state.forms[it.id] || [])
    choice(menu, form.label, () => ask({do: "kind", ...to(it), kind: form.kind, ...(form.columns ? {columns: form.columns} : {}), ...(form.popout ? {popout: true} : {})}));
}
// ---- pages and tabs: the page shown and its tab, what the top bar shows them by, and new ones
const goTo = go => {                    // as a tile of the bar does (scripts.js MENU)
  const [step, row, at] = go.split(":"), inner = row && root.findByName(row, true), master = root.findByName("master");
  if (inner) inner.set("x", +at, "script");
  if (master) master.set("x", +step, "script");
};
function visited() {                    // show the page or the tab just made, once the layout it came in has started its rows
  if (!visit || !state) return;
  const {had, tabsOf, page: shown} = visit, pages = state.doc.pages;
  visit = null;
  const page = pages.find(p => shown ? p.id === shown : tabsOf ? p.id === tabsOf : !had.has(p.id));
  if (!page) return;
  const show = left => {
    if (!on || !state) return;
    if (tabsOf) {
      const row = widgets().find(i => i.page.id === tabsOf && i.w.kind === "tab_row"), n = row && control(row);
      if (n) n.set("x", page.tabs.length - 1, "script");
    } else if (state.pages[page.id]) goTo(state.pages[page.id].goes[0]);
    later();
    if (left) setTimeout(() => show(left - 1), 120);        // a layout sent whole puts back the step it had, once its rows start
  };
  requestAnimationFrame(() => show(1));
}
function line(cls) { const d = Object.assign(document.createElement("div"), {className: cls}); menu.append(d); return d; }
function pressed(into, text, isOn, act) {
  const b = Object.assign(document.createElement("button"), {type: "button", textContent: text, onclick: act});
  b.classList.toggle("on", isOn); into.append(b); return b;
}
function head(text) { menu.append(Object.assign(document.createElement("p"), {textContent: text})); }
function field(id, value, act, most) {
  const input = Object.assign(document.createElement("input"), {type: "text", id, maxLength: most, autocomplete: "off", value});
  input.addEventListener("change", () => act(input.value));
  menu.append(input);
}
function colours(now, act, tabs) {      // the palette's, and any other; `tabs`: "its tab's" too
  const swatches = line("esw");
  for (const c of state.colours) if (tabs || c.rgb) {
    const b = pressed(swatches, c.rgb ? "" : c.label, same(now, c.colour), () => act(c.colour));
    b.title = c.label;
    if (c.rgb) b.style.background = c.rgb; else b.className += " tab";
  }
  const own = Object.assign(document.createElement("input"), {type: "color", title: "Any color", value: now.rgb || "#ffffff"});
  own.addEventListener("change", () => act({rgb: own.value}));
  swatches.append(own);
}
const MENUS = [["inputs", "Inputs"], ["routing", "Routing"], ["setup", "Setup"]];
function fillPages() {                  // kept open over its edits, but one that shows another page
  menu.textContent = "";
  const {page, tab} = here;
  if (!page) return;
  const op = more => ask({page: page.id, ...more}), tabs = page.tabs || [];
  const made = (edit, tabsOf = null) => { visit = {had: new Set(state.doc.pages.map(p => p.id)), tabsOf}; ask(edit); };
  head(`This page: ${page.title}${page.source ? "" : " (yours)"}`);
  field("epname", page.title, v => op({do: "page", key: "title", value: v.trim() || (page.source ? null : v)}), 40);
  if (page.menu !== "perform") {
    const row = line("eopt");
    for (const [id, text] of MENUS) pressed(row, text, page.menu === id, () => op({do: "page", key: "menu", value: id}));
    const alike = state.doc.pages.filter(p => p.menu === page.menu && !p.hidden), at = alike.indexOf(page);
    pressed(row, "◂ Earlier", false, () => op({do: "order", by: -1})).disabled = at === 0;
    pressed(row, "Later ▸", false, () => op({do: "order", by: 1})).disabled = at === alike.length - 1;
  }
  colours(page.colour || {}, colour => op({do: "page", key: "colour", value: colour}));
  if (tab) {
    head(`This tab: ${tab.label || tab.id}`);
    field("etname", tab.label, v => op({do: "tab", tab: tab.id, key: "label", value: v}), 40);
    colours(tab.colour || {}, colour => op({do: "tab", tab: tab.id, key: "colour", value: colour}));
    if (tab.id.startsWith("tab:") || !page.source) choice(menu, `Delete tab ${tab.label || tab.id}`, () => op({do: "delete_tab", tab: tab.id}));
  }
  head("Make");
  if (!tabs.some(t => t.output)) choice(menu, tabs.length ? "New tab" : "New tab: this page gets two, all it shows on the first", () => made({do: "new_tab", page: page.id}, page.id));
  choice(menu, `Copy page ${page.title}`, () => made({do: "copy_page", page: page.id}));
  const row = line("eopt");
  for (const [id, text] of MENUS) pressed(row, `New page in ${text}`, false, () => { closePanes(); made({do: "new_page", menu: id}); });
  choice(menu, "Start from blank", () => made({do: "blank"}), "Hides every page, and makes an empty one");
  head("Take away");
  const alone_ = alone(), others = state.doc.pages.some(p => p !== page && !p.hidden);
  choice(menu, alone_.only ? `Clear tab ${tab.label || tab.id}` : `Clear page ${page.title}`, () => op({do: "clear", ...alone_}),
    alone_.only ? "All that this tab alone shows" : tabs.length ? "All it holds, on every tab" : "All it holds");
  const last = [choice(menu, `Hide page ${page.title}`, () => op({do: "hide"}))];
  if (!page.source) last.push(choice(menu, `Delete page ${page.title}`, () => op({do: "delete_page"})));
  if (!others) for (const b of last) { b.disabled = true; b.title = "The only page shown: show another first"; }
  const hidden = state.doc.pages.filter(p => p.hidden);
  if (hidden.length) head("Hidden pages");
  for (const p of hidden) {
    const back = edit => () => { visit = {page: p.id}; ask({page: p.id, ...edit}); };
    choice(menu, `Show ${p.title}`, back({do: "show"})).dataset.page = p.id;
    if (p.source && (p.ownership === "edited" || (p.tabs || []).some(t => t.ownership === "edited")))
      choice(menu, `Show ${p.title} as the app makes it`, back({do: "regenerate", tab: null}), "What was edited there is thrown away");
  }
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const bound = v => typeof v === "object" ? Object.values(v)[0] : v;             // an address for each tab: the first's
function called(address) {              // an address as the module's and the parameter's names
  for (const m of has.modules) for (const p of m.params) if (p.address === address) return `${m.label} · ${p.name}`;
  return address;
}
const PLAYS = {fader: ["float"], wheel: ["float"], zoom_rocker: ["float"], xy: ["float"], joystick: [], choice: ["choice", "inputs"], button: ["toggle", "trigger"],
  colour_pad: ["color"], text: ["text"]};
function fillEdit() {                   // what the selected control plays, and its name, colour and settings: kept open over its edits
  menu.textContent = "";
  const it = items.find(i => i.id === sel), may = (it && state.can[it.id]) || [];
  if (!it) return;
  const op = more => ask({...to(it), ...more}), w = it.w;
  head(state.names[it.id] || w.kind);
  if (may.includes("bind")) for (const [field, a] of Object.entries(w.bind)) {
    const each = typeof a === "object" ? " (one for each tab)" : "";
    if (w.kind === "joystick" && field === "y") continue;
    const b = pressed(menu, `${{address: "Plays", x: w.kind === "joystick" ? "Plays" : "X plays", y: "Y plays"}[field]}: ${called(bound(a))}${each}…`, false, () => {
      closePanes();
      const pads = field === "address" || field === "y" ? [] : [w.kind];
      picking = {level: [], find: "", type: "", unplaced: false, title: `${state.names[it.id] || w.kind} plays:`,
                 takes: r => !!r.bind && (r.pad ? pads.includes(r.kind) : PLAYS[w.kind].includes(r.type)),
                 act: r => op({do: "bind", bind: r.pad || field === "address" ? r.bind : {[field]: r.bind.address}})};
      showLibrary();
    });
    b.dataset.field = field;
  }
  if (may.includes("label")) {
    head(w.kind === "label" ? "Text" : "Name (empty: its parameter's)");
    field("ename", (w.kind === "label" ? w.settings.text : w.label) || "", v => op({do: "label", label: v}), 60);
  }
  if (may.includes("colour")) {
    head("Color");
    colours(w.colour || {role: "tab"}, colour => op({do: "colour", colour}), true);
  }
  const tabs = it.page.tabs || [];
  if (tabs.length > 1 && w.kind !== "tab_row") {        // which of its page's tabs it shows on: each switched on or off
    head("Shows on");
    const row = line("eopt"), parts = widgets().filter(i => i.page === it.page && i.id.replace(/~+$/, "") === it.id.replace(/~+$/, ""));
    const on = tabs.filter(t => parts.some(i => !i.tabs || i.tabs.includes(t.id))).map(t => t.id);
    for (const t of tabs) pressed(row, t.label || t.id, on.includes(t.id),
      () => ask({do: "tabs", page: it.page.id, id: it.id, tabs: on.includes(t.id) ? on.filter(i => i !== t.id) : [...on, t.id]})).dataset.tab = t.id;
  }
  for (const row of state.settings[w.kind] || []) if (may.includes(row.key)) {
    head(row.label);
    const options = line("eopt"), now = (w.settings || {})[row.key] ?? null;
    for (const o of row.options) pressed(options, o.label, same(now, o.value), () => op({do: "set", key: row.key, value: o.value}));
  }
}
function fillWarnings() {
  menu.textContent = "";
  for (const w of warnedHere()) {
    if (!w.widgets.length) menu.append(Object.assign(document.createElement("p"), {textContent: told(w)}));   // the whole layout's: nothing to select
    else choice(menu, told(w), () => { if (items.some(i => i.id === w.widgets[0])) select(w.widgets[0]); else say("It is on another tab of this page"); });
  }
  if (state.notes.length) menu.append(Object.assign(document.createElement("p"), {textContent: "Not shown yet:"}));
  for (const n of state.notes) menu.append(Object.assign(document.createElement("p"), {textContent: n}));
}
const tray = page => state.doc.unplaced.filter(u => u.page === page.id);      // what the generator would have put on this edited page
// ---- the Library: every control the page can have, by where it sits in the patch (a Group, its modules, their controls), one level at a
// time, then by type. Made and filtered here, of what the page was told: nothing is asked of the host until a control is added.
// A place: {key, label, head: the heading it is under, whole: the row that adds all of it, kids: places, rows: controls}.
// A row: what it adds (bind, from, whole or blank) and {name, kind, colour, why: it can't be added, on: the widgets that play it, free: it is on no page}.
const TYPES = [["", "All"], ["fader", "Faders"], ["button", "Buttons"], ["choice", "Choices"], ["colour_pad", "Colors"], ["xy", "XY pads"]];
const TYPE_OF = {wheel: "fader", zoom_rocker: "fader", mark_fader: "fader", preset: "button", salvo: "button", crosspoint: "choice", xy_router: "choice",
  joystick: "xy", mark_xy: "xy"};       // the types the other kinds are listed with; any not here, and no type of its own, under All alone
const kindFor = type => Object.keys(PLAYS).find(k => PLAYS[k].includes(type));       // what a parameter of a type is added as
const plays = bind => Object.values(bind || {}).flatMap(a => typeof a === "object" ? Object.values(a) : [a]);
const view = () => picking || library;
const shelf = () => shelved || !!picking;               // whether its panel is open
let listing = null, listingOf = [], listed = null;      // the places as last made, what they were made of, and those the panel shows
function places() {
  const {page, tab} = here, of = [state.doc, has, state.palette, state.colours, page, tab];
  if (listing && of.every((v, k) => v === listingOf[k])) return listing;
  listingOf = of;
  const on = new Map(), put = (key, it, t) => { if (!on.has(key)) on.set(key, []); on.get(key).push({it, tab: t}); };
  for (const it of widgets()) {
    put(`id ${it.id.replace(/~+$/, "")}`, it, null);
    if (it.w.settings && it.w.settings.of) put(`id ${it.w.settings.of}`, it, null);
    for (const a of Object.values(it.w.bind || {})) for (const [t, one] of typeof a === "object" ? Object.entries(a) : [[null, a]]) {
      put(one, it, t);
      if (it.w.kind === "joystick") put(String(one).replace(/_speed$/, ""), it, t);     // it is made of the pan and tilt whose speeds it plays
    }
  }
  const left = page ? tray(page) : [], alike = list => list.slice().sort().join(" "), waiting = new Map(left.map(u => [u.from || alike(plays(u.bind)), u]));
  const row = r => {
    const all = r.plays || plays(r.bind), key = r.from && waiting.has(r.from) ? r.from : alike(all), u = waiting.get(key);
    r.on = [...(r.from && on.get(`id ${r.from}`) || []), ...all.flatMap(a => on.get(a) || [])];
    r.free = !!u || !r.blank && (all.length ? !all.every(a => on.has(a)) : !r.on.length);
    if (u) { r.waits = u; waiting.delete(key); }        // of one tab's: added on the tab shown
    return r;
  };
  const own = {role: "tab"};
  const rows = g => [...g.pads.map(p => row({name: `${p.name} (a pad)`, pad: true, kind: p.kind, bind: p.bind || {x: p.x, y: p.y}, colour: own})),
    ...g.params.map(p => row({name: p.name, type: p.type, kind: kindFor(p.type), bind: p.bind || {address: p.address}, colour: own}))];
  const wholes = new Map(has.wholes.map(o => [o.id, {name: `${o.label}, whole: a card of ${o.count} control${o.count === 1 ? "" : "s"}`, whole: o.id, kind: "container", colour: own}]));
  const groups = new Map(), loose = [];
  for (const m of has.modules) {
    const at = {key: m.id, label: m.group ? m.short : m.label, words: `${m.label} ${m.id}`, head: m.group ? "" : m.head || "Modules in no Group", whole: wholes.get(m.id), rows: rows(m), kids: []};
    if (!m.group) { loose.push(at); continue; }
    if (!groups.has(m.group.id)) groups.set(m.group.id, {key: m.group.id, label: m.group.name, words: m.group.id, head: "Groups", whole: wholes.get(m.group.id), rows: [], kids: []});
    groups.get(m.group.id).kids.push(at);
  }
  const labels = new Map((page && page.tabs || []).map(t => [t.id, t.label || t.id]));
  const follows = (page && has.follows[page.id] || []).map((f, k) => ({key: `follows ${k}`, label: f.label, small: f.tabs.map(t => labels.get(t) || t).join(", "), rows: rows(f), kids: []}));
  const made = state.palette.map(g => ({key: `made ${g.source}`, label: `Copy from ${g.page}`, head: "Not in the patch", kids: [], rows: g.widgets.map(w => row({
    name: w.kind === "container" ? w.label : `${w.label} (${w.kind.replace("_", " ").replace("colour", "color")})`, from: w.id, kind: w.kind, plays: w.plays, colour: w.colour || own,
    why: page && g.source === page.source ? "" : w.why}))}));
  const blank = {key: "blank", label: "Text and boxes", head: "Not in the patch", kids: [], rows: [["text", "Text", "label"], ["box", "Box", "container"]].map(
    ([is, name, kind]) => row({name, kind, blank: is, colour: own}))};
  const rest = [...waiting.values()].map(u => row({name: called(u.address), bind: u.bind, from: u.from, kind: "", colour: own}));     // none of the above adds it as it was
  listing = {key: "", label: "Patch", rows: [], kids: [
    ...(follows.length ? [{key: "follows", label: "Follows the tabs", head: "This page's tabs", rows: [], kids: follows}] : []),
    ...groups.values(), ...loose, blank,
    ...(rest.length ? [{key: "rest", label: "Generated for this page", head: "Not in the patch", rows: rest, kids: []}] : []), ...made]};
  return listing;
}
const passes = r => { const v = view();                 // a control, through the filters
  return (picking ? picking.takes(r) : !v.type || (TYPE_OF[r.kind] || r.kind) === v.type) && (!v.unplaced || r.free); };
const under_ = at => [...at.rows, ...at.kids.flatMap(under_)];
// a place added whole: with no type picked, and of those on no page only while none of it is on one
const wholeOf = at => !picking && at.whole && !library.type && (!library.unplaced || under_(at).every(r => !r.on.length)) ? at.whole : null;
function picture(r) {                    // the kind a row is added as, small, in its colour
  const c = r.colour && r.colour.role === "tab" ? here.tab && here.tab.colour || here.page && here.page.colour || {} : r.colour || {};
  const rgb = c.rgb || (state.colours.find(s => same(s.colour, c)) || {}).rgb || "#999";
  const box = (x, y, w, h, fill = "none") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="1.5" fill="${fill}"/>`, full = "currentColor";
  const drawings = {fader: box(6, 1, 8, 18) + box(6, 10, 8, 9, full), wheel: box(6, 1, 8, 18) + '<path d="M6 5h8M6 8h8M6 12h8M6 15h8"/>',
    zoom_rocker: box(5, 1, 10, 18) + '<path d="M10 4v4M8 6h4M8 14h4"/>', button: box(2, 5, 16, 10, full), choice: box(1, 6, 18, 8) + box(1, 6, 6, 8, full) + '<path d="M13 6v8"/>',
    xy: box(2, 2, 16, 16) + '<path d="M2 12h16M8 2v16"/>', joystick: '<circle cx="10" cy="10" r="8"/><circle cx="10" cy="10" r="3" fill="currentColor"/>',
    colour_pad: '<rect x="1" y="3" width="18" height="14" rx="1.5" fill="url(#ehues)" stroke="none"/>', text: '<path d="M4 5h12M10 5v11"/>', label: '<path d="M4 5h12M10 5v11"/>',
    container: box(1, 2, 18, 16) + box(4, 8, 3, 7, full) + box(9, 8, 3, 7, full) + '<path d="M4 5h8"/>',
    crosspoint: box(2, 2, 16, 16) + box(2, 2, 6, 6, full) + '<path d="M8 2v16M13 2v16M2 8h16M2 13h16"/>'};
  const kind = {mark_fader: "fader", mark_xy: "xy", preset: "button", salvo: "button", xy_router: "crosspoint"}[r.kind] || r.kind;
  const el = Object.assign(document.createElement("span"), {className: "epic", innerHTML: `<svg viewBox="0 0 20 20">${drawings[kind] || box(2, 5, 16, 10)}</svg>`});
  el.style.color = rgb;
  return el;
}
const FOUND_MOST = 80;                  // rows a search lists: past them, more of the name
function drawLibrary() {
  const v = view(), list = $("elist"), trail = $("etrail"), types = $("etypes"), was = list.scrollTop, way = [listed = places()];
  for (const key of v.level) { const next = way[way.length - 1].kids.find(k => k.key === key); if (!next) break; way.push(next); }
  const level = way.slice(1).map(p => p.key);           // as far down v.level as there is now: that is kept, for a page shown again in a moment
  const at = way[way.length - 1], find = v.find.trim().toLowerCase(), go = (...level) => { v.level = level; drawLibrary(); list.scrollTop = 0; };
  const button = (into, text, act) => { const b = Object.assign(document.createElement("button"), {type: "button", textContent: text, onclick: act}); into.append(b); return b; };
  const small = (b, text) => b.append(Object.assign(document.createElement("small"), {textContent: text}));
  $("elname").textContent = picking ? picking.title : `Library${alone().only ? ": for this tab alone" : ""}`;
  types.style.display = picking ? "none" : "";
  for (const b of types.children) b.classList.toggle("on", b.value === v.type);
  if ($("efind").value !== v.find) $("efind").value = v.find;
  $("eunplaced").checked = v.unplaced;
  trail.textContent = "";
  way.forEach((p, k) => {
    if (k) trail.append(" › ");
    button(trail, p.label, () => go(...level.slice(0, k))).disabled = p === at;
  });
  if (find && at.key) button(trail, "Search the whole patch", () => go()).id = "ewiden";
  list.textContent = "";
  const say = text => list.append(Object.assign(document.createElement("p"), {textContent: text}));
  const control = (r, where) => {
    const line = Object.assign(document.createElement("div"), {className: "erow"});
    const b = button(line, r.name, () => {
      if (lifted) return;
      if (picking) { const {act} = picking; closePanes(); act(r); } else add(r, [W / 2, H / 2]);
    });
    b.prepend(picture(r));
    b.row = r; b.disabled = !!r.why && !picking;
    if (where) small(b, where);
    if (r.why) small(b, r.why);
    if (r.on && r.on.length && !picking) {
      const seen = nearest(r.on), title = `On ${seen.it.page.title}: select it there`, mark = button(line, "✓", () => reveal(seen));
      mark.className = "emark"; mark.title = title; mark.setAttribute("aria-label", title);
    }
    list.append(line);
  };
  if (find) {
    const words = find.split(/\s+/), found = [];
    const look = (p, up, path, text) => {
      const whole = wholeOf(p), hits = r => words.every(w => `${text} ${r.name}`.toLowerCase().includes(w));
      if (whole && hits(whole)) found.push([whole, up]);
      for (const r of p.rows) if (passes(r) && hits(r)) found.push([r, path]);
      for (const k of p.kids) look(k, path, path ? `${path} › ${k.label}` : k.label, `${text} ${k.label} ${k.words || ""}`);
    };
    look(at, ...[-1, way.length].map(k => way.slice(1, k).map(p => p.label).join(" › ")), way.slice(1).map(p => `${p.label} ${p.words || ""}`).join(" "));
    const named = ([r]) => r.name.toLowerCase().includes(find) ? 0 : 1;
    found.sort((a, b) => named(a) - named(b));          // those called that before those in a place called that
    for (const [r, path] of found.slice(0, FOUND_MOST)) control(r, path);
    if (found.length > FOUND_MOST) say(`${found.length - FOUND_MOST} more: type more of the name`);
    if (!found.length) say(at.key ? `Nothing in ${at.label} is called that` : "Nothing is called that");
  } else {
    let head = "", any = false;
    const whole = wholeOf(at);
    if (whole) { control(whole); any = true; }
    for (const k of at.kids) {
      const count = under_(k).filter(passes).length;
      if (!count) continue;
      any = true;
      if (k.head && k.head !== head) say(head = k.head);
      const b = button(list, `${k.label} (${count})`, () => { if (!lifted) go(...level, k.key); });
      b.className = "eplace"; b.dataset.key = k.key;
      if (k.small) small(b, k.small);
      if (!picking && k.whole) { b.row = k.whole; b.title = "Drag it onto the page to add it whole"; }
    }
    for (const r of at.rows) if (passes(r)) { control(r); any = true; }
    if (!any) say(v.unplaced ? "All of these are on a page" : "None here of this type");
  }
  list.scrollTop = was;
}
function showLibrary() {                // its panel open or shut, and the page beside it
  const open = shelf() && on;
  addPane.classList.toggle("open", open);
  $("eaddb").classList.toggle("on", shelved);
  if (document.documentElement.classList.contains("shelf") !== open) { document.documentElement.classList.toggle("shelf", open); fit(); }
  if (open) { drawLibrary(); $("elist").scrollTop = 0; }
}
// of the places a control is on ({it, tab}), the one to go to: shown now, else on this page, else the first
const nearest = seen => seen.find(s => items.includes(s.it) && (!s.tab || !here.tab || s.tab === here.tab.id)) || seen.find(s => s.it.page === here.page) || seen[0];
function reveal({it, tab}) {            // its page and its tab shown, and it selected there
  playing = false; toPage(); closePanes();
  const {page} = it, all = (page.tabs || []).map(t => t.id), may = tab ? [tab] : it.tabs || all;
  const want = here.page === page && here.tab && may.includes(here.tab.id) ? here.tab.id : may[0], goes = (state.pages[page.id] || {goes: []}).goes;
  const k = all.indexOf(want);
  if (here.page !== page || want && (!here.tab || want !== here.tab.id)) {
    if (goes.length && (here.page !== page || goes.length === all.length)) goTo(goes[k] || goes[0]);
    const row = widgets().find(i => i.page === page && i.w.kind === "tab_row" && i.w.settings && i.w.settings.tabs), n = row && control(row);
    if (n && want) n.set("x", row.w.settings.tabs.indexOf(want), "script");
  }
  sel = it.id;
  later();
}
function add(row, centre) {
  if (!here.page) return;
  playing = false; toPage();
  addedFrom = new Set(widgets().map(i => i.id));
  const what = ["from", "whole", "blank", "bind"].find(k => row[k]), waits = library.unplaced && row.waits;
  ask({do: "add", page: here.page.id, [what]: row[what], centre: centre.map(Math.round), ...(waits && waits.tab && here.tab ? {only: here.tab.id} : alone())});
}
// ---- a row of the Library dragged onto the page; a finger's drag along the list scrolls it, so it lifts a row by a drag sideways
let lift = null, lifted = false;        // the row under the pointer; whether that pointer dragged it, so its click adds nothing
addPane.addEventListener("pointerdown", e => {
  lifted = false;
  const button = e.target.closest("button");
  if (picking || !button || !button.row || button.disabled) return;
  lift = {pointer: e.pointerId, button, start: [e.clientX, e.clientY], ghost: null};
  button.setPointerCapture(e.pointerId);        // a quick drag has left the pane by its first move
});
addPane.addEventListener("pointermove", e => {
  if (!lift || e.pointerId !== lift.pointer) return;
  if (!lift.ghost) {
    const dx = Math.abs(e.clientX - lift.start[0]), dy = Math.abs(e.clientY - lift.start[1]);
    if (Math.hypot(dx, dy) < 8 || e.pointerType === "touch" && dx < dy) return;
    lifted = true;
    lift.ghost = Object.assign(document.createElement("div"), {id: "eghost", textContent: lift.button.row.name});
    document.body.append(lift.ghost);
  }
  lift.ghost.style.left = `${e.clientX}px`; lift.ghost.style.top = `${e.clientY}px`;
});
function put(e, cancelled) {
  if (!lift || e.pointerId !== lift.pointer) return;
  const {ghost, button} = lift, [x, y] = at(e);
  lift = null;
  setTimeout(() => { lifted = false; if (on && state && !lift) render(); }, 50);    // past the click this ends in: a row drawn again would lose it, and a drag's adds nothing
  if (!ghost) return;
  ghost.remove();
  if (cancelled || !state || !here.page || x < 0 || y < 0 || x > W || y > H) return;
  add(button.row, [x, y]);
}
addPane.addEventListener("pointerup", e => put(e, false));
addPane.addEventListener("pointercancel", e => put(e, true));
addPane.addEventListener("lostpointercapture", e => put(e, true));
ebtn.addEventListener("click", () => ask("begin"));
$("edone").addEventListener("click", () => { if (!online && pending.length) say(DOUBT); ask("end"); leave(); });
$("earrange").addEventListener("click", () => { playing = false; render(); });
$("eplay").addEventListener("click", () => { playing = true; sel = null; closePanes(); render(); });
$("eundo").addEventListener("click", () => ask({do: "undo"}));
$("eredo").addEventListener("click", () => ask({do: "redo"}));
$("eonly").addEventListener("click", () => { only = !only; closePanes(); render(); if (shelf()) drawLibrary(); });
$("edelete").addEventListener("click", remove);
$("eturn").addEventListener("click", turn);
$("ecopy").addEventListener("click", copy);
$("ekind").addEventListener("click", () => pane(fillKind));
$("eedit").addEventListener("click", () => pane(fillEdit));
$("eaddb").addEventListener("click", () => { closePanes(); shelved = !shelved; lifted = false; showLibrary(); });
$("elclose").addEventListener("click", () => { if (picking) closePanes(); else { shelved = false; showLibrary(); } });
$("efind").addEventListener("input", () => { view().find = $("efind").value; drawLibrary(); $("elist").scrollTop = 0; });
$("eunplaced").addEventListener("change", () => { view().unplaced = $("eunplaced").checked; drawLibrary(); });
for (const [value, textContent] of TYPES)
  $("etypes").append(Object.assign(document.createElement("button"), {type: "button", value, textContent, onclick: () => { library.type = value; drawLibrary(); }}));
$("epages").addEventListener("click", () => pane(fillPages));
$("eregen").addEventListener("click", () => pane(fillRegenerate));
$("ewarn").addEventListener("click", () => pane(fillWarnings));
$("eflip").addEventListener("click", () => bar.classList.toggle("top"));
window.addEventListener("keydown", e => {
  if (!on || playing || e.target.tagName === "INPUT" && e.target.type !== "checkbox") return;
  const step = e.shiftKey ? 1 : grid(), move = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[e.key];
  const z = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z", y = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y";
  if (move && sel) nudge(...move);
  else if ((e.key === "Delete" || e.key === "Backspace") && sel) remove();
  else if (z || y) ask({do: y || e.shiftKey ? "redo" : "undo"});
  else if (e.key === "Escape" && sel) select(null);       // with none selected, it leaves Fullscreen (start.js)
  else return;
  e.preventDefault();
});
// ---- what the host says
// Editing is for a mouse and a keyboard (the user, 2026-12-22): a page whose main pointer is a finger, a tablet's or a
// phone's, only plays, whatever the setting says. The editor's own window always edits
const mouse = matchMedia("(hover: hover) and (pointer: fine)");
let allowed = false;
mouse.onchange = () => builder.offered(allowed);      // a mouse came or went (not addEventListener: Safari has it from 14)
builder.offered = may => {              // whether pages may edit: on connect, and whenever it changes (the setting, an Output on air)
  allowed = may;
  may = may && (HOST || mouse.matches);
  document.documentElement.classList.toggle("can-edit", !!may);
  if (!may && allowed && (on || wanted)) ask("end");      // its mouse went: the turn is free for another page
  if (!may && on) leave();
};
builder.hello = h => {
  const back = on && (HOST || mouse.matches);   // editing, on a new socket: the turn went with the old one. If it may not now, the answer says why
  const unanswered = pending.length > 0;
  builder.offered(h.edit);
  kept = [];
  if (unanswered && !(on && h.epoch === epoch)) { pending = []; doubt = true; }     // it may not edit now, or the app started again and knows nothing of it
  if (pending.length && pending[0].n) pending[0].lost = true;      // asked again once the turn is back (next)
  if (back || asking || HOST && !wanted) turnTo("begin");    // the editor's window starts editing by itself; asking: the answer went with the old socket
  else if (doubt) { doubt = false; say(DOUBT); }
};
function settle() {                      // the layout held for the answer
  const drew = kept.some(m => m.layout || m.parts);
  for (const m of kept) { arranged(m); remade = remade || !m.moves; }
  kept = [];
  if (drew) for (const n of updating) n.env.update();         // the tab rows put back the page and tab shown now, not a frame on
}
builder.waits = () => asking || pending.some(p => p.n);      // the host is at work for this page
builder.keeps = m => { if (!pending.length || !pending[0].n) { remade = remade || !m.moves; return false; } kept.push(m); return true; };
function merged(m) {                    // the state, of which the host says what changed ("parts": of those by id, entry by entry)
  const s = {...state, ...m.editing};
  if (m.editing.doc) s.doc = {...m.editing.doc, pages: m.editing.doc.pages.map(p => typeof p === "string" ? state.doc.pages.find(o => o.id === p) : p)};
  for (const [key, {set, gone}] of Object.entries(m.parts)) {
    s[key] = {...state[key], ...set};
    for (const id of gone) delete s[key][id];
  }
  return s;
}
builder.heard = m => {
  const done = pending.length && m.n !== undefined && pending[0].n === m.n ? pending.shift() : null;
  settle();
  if (!done && m.n < since) return;     // an edit asked again has the number it had before the last start
  asking = false;
  const errors = [...m.error ? [m.error] : [], ...doubt || !m.editing && pending.length ? [DOUBT] : []];
  doubt = false;
  if (errors.length) say(errors.join(". "), m.held);
  if (m.error && done && done.visits) visit = null;
  if (!m.editing) { wanted = false; if (on) leave(); return; }     // refused, or its turn is over: a state still on its way is nothing to it
  if (!wanted) return;                  // a state sent as this page stopped editing: it has no turn
  state = m.parts && state ? merged(m) : m.editing;
  if (state.modules) has = {modules: state.modules, wholes: state.wholes, follows: state.follows};
  if (!on) enter();
  if (addedFrom && done && done.adds) {     // not a "~" part, new too when a tab is first edited alone
    const made = widgets().find(i => i.id.startsWith("added/") && !addedFrom.has(i.id)); addedFrom = null; if (made) sel = made.id; }
  // a control the layout update drew again has lost what the host's feedback had set (a colour, a name's fit): all of it again
  if (remade) askSync(true);
  remade = false;
  next();
  render();
  later(refill);
  if (done && done.visits) visited();
};
builder.drawn = () => { if (on) { if (!ov.isConnected) stage.append(ov); render(); later(); } };
window.__lumen = window.__lumen || {};
window.__lumen.builder = {get on() { return on; }, get state() { return state; }, get selected() { return sel; }, get here() { return here; },
  get items() { return items; }, get pending() { return pending.length; }, frameOf, select, ask};
}
