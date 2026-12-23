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
let kept = [];                          // the layout an answer brings, held until the state that goes with it comes
let remade = false;                     // a layout or an update drew controls again since the last answer
let has = {modules: [], wholes: [], follows: {}};   // what the patch has to bind and to add whole: sent as it changes, not with every state
let picking = null;                     // the picker's: what to do with the parameter picked, and which may be
let opened = null;                      // the module the picker shows open
let only = false;                       // an edit is one to the tab shown alone, not to every tab that shares the widget
let visit = null;                       // what to show once the edit asked has made it: {had: the ids there were, tabsOf: the page a tab was added to, or null for a page}
let wanted = false;                     // this page asked to edit, and hasn't asked to stop
const grid = () => state.grid;
const snap = v => Math.round(v / grid()) * grid();
function ask(edit, shows) {
  if (typeof edit === "string") { wanted = edit !== "end"; pending = []; since = ++numbers; wsSend({edit, n: since}); return; }
  const last = pending[pending.length - 1];
  if (last && !last.n && shows && shows.to && last.to && last.id === shows.id && last.edit.only === edit.only) {   // still waiting: where it ends up
    last.to = shows.to; last.edit = edit;
    if (last.to.every((v, k) => v === last.from[k])) pending.pop();         // back where it was: nothing to ask
  } else pending.push({edit, ...shows, visits: !!visit && !pending.some(p => p.visits), adds: edit.do === "add" || edit.do === "copy"});
  next();
  render();
}
function next() {
  const p = pending[0];
  if (p && !p.n) { p.n = ++numbers; wsSend({edit: p.edit, n: p.n}); }
}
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
// where a widget stands now: the document's frame, but for a Nest control, which stands where its output's routing puts it
const frameOf = it => (it.w.settings && it.w.settings.inputs && drawn(it)[0]) ? onCanvas(drawn(it)[0].el) : it.frame;
function barTab(tabs) {                 // of a page whose tabs are the top bar's tiles (a Nest page): the one its hidden row, "master", has picked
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
  $("eaddb").textContent = left ? `Add… (${left})` : "Add…";
  $("eaddb").title = left ? `${left} of the patch's controls would be on this page, had it not been edited` : "";
  $("eaddb").disabled = $("epages").disabled = playing || !here.page;
  $("eregen").disabled = playing || !here.page || !here.page.source || !editedHere();
  const warned = warnedHere().length, cant = state.notes.length;
  $("ewarn").textContent = warned + cant ? `⚠ ${warned + cant}` : "";
  $("ewarn").style.display = warned + cant ? "" : "none";
}
const alone = () => only && here.tab && here.page.tabs.length > 1 ? {only: here.tab.id} : {};
const to = it => ({page: it.page.id, id: it.id, ...alone()});           // the widget an edit is to, and on which tab if on one alone
const later = then => requestAnimationFrame(() => requestAnimationFrame(() => { render(); if (then) then(); }));   // once the layout's scripts have run and it is drawn
function refill() {                     // an open list, as the state is now
  if (!on || !state || !menu.classList.contains("open")) return;
  if (menu.filled === fillEdit) { if (sel) fillEdit(); else closePanes(); }
  if (menu.filled === fillPages) { if (here.page) fillPages(); else closePanes(); }
}
function select(id) { sel = id; closePanes(); render(); }
function closePanes() { menu.classList.remove("open"); addPane.classList.remove("open"); }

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
}
function leave() {
  on = false; state = null; sel = null; drag = null; pending = []; wanted = false; listedOf = null;
  settle();
  release(); closePanes();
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
function pane(el, fill) {             // open it with what `fill` lists, or close it when it shows that already
  const again = el.classList.contains("open") && el.filled === fill;
  closePanes();
  if (!again) { fill(); el.filled = fill; el.classList.add("open"); }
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
    choice(menu, form.label, () => ask({do: "kind", ...to(it), kind: form.kind, ...(form.columns ? {columns: form.columns} : {})}));
}
// ---- pages and tabs: the page shown and its tab, what the top bar shows them by, and new ones
const goTo = go => {                    // as a tile of the bar does (scripts.js MENU)
  const [step, row, at] = go.split(":"), inner = row && root.findByName(row, true), master = root.findByName("master");
  if (inner) inner.set("x", +at, "script");
  if (master) master.set("x", +step, "script");
};
function visited() {                    // show the page or the tab just made, once the layout it came in has started its rows
  if (!visit || !state) return;
  const {had, tabsOf} = visit, pages = state.doc.pages;
  visit = null;
  const page = pages.find(p => tabsOf ? p.id === tabsOf : !had.has(p.id));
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
  const own = Object.assign(document.createElement("input"), {type: "color", title: "Any colour", value: now.rgb || "#ffffff"});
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
    const alike = state.doc.pages.filter(p => p.menu === page.menu), at = alike.indexOf(page);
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
  if (!page.source) choice(menu, `Delete page ${page.title}`, () => op({do: "delete_page"}));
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
      picking = {title: "Play:", kinds: PLAYS[w.kind], pads: field === "address" || field === "y" ? [] : [w.kind], page: it.page,
                 act: (bind, pad) => op({do: "bind", bind: pad || field === "address" ? bind : {[field]: bind.address}})};
      opened = null; $("efind").value = "";
      pane(addPane, fillPick);
    });
    b.dataset.field = field;
  }
  if (may.includes("label")) {
    head(w.kind === "label" ? "Text" : "Name (empty: its parameter's)");
    field("ename", (w.kind === "label" ? w.settings.text : w.label) || "", v => op({do: "label", label: v}), 60);
  }
  if (may.includes("colour")) {
    head("Colour");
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
function patchGroups(page, plays) {     // the patch's parameters and pads `plays` lets through, by module, those that follow the page's tabs first
  const labels = new Map((page.tabs || []).map(t => [t.id, t.label || t.id]));
  const follows = (has.follows[page.id] || []).map((f, k) => ({...f, key: `follows ${k}`, label: `${f.label} · follows the tabs (${f.tabs.map(t => labels.get(t)).join(", ")})`}));
  return [...follows, ...has.modules.map(m => ({...m, key: m.id}))].map(g => ({key: g.key, label: g.label, id: g.id, rows: [
    ...g.pads.filter(p => plays(p.kind, true)).map(p => ({name: `${p.name} (a pad)`, pad: true, bind: p.bind || {x: p.x, y: p.y}})),
    ...g.params.filter(p => plays(p.type, false)).map(p => ({name: p.name, bind: p.bind || {address: p.address}}))]}));
}
function listed(title, groups, act, again) {      // the groups in the finder's list: each a line that opens it, or, once a name is typed, the rows it finds
  const list = $("elist"), find = $("efind").value.trim().toLowerCase();
  list.textContent = "";
  const head = text => list.append(Object.assign(document.createElement("p"), {textContent: text}));
  head(title);
  let left = 80;
  for (const g of groups) {
    const found = g.rows.filter(p => !find || `${g.label} ${g.id || ""} ${p.name}`.toLowerCase().includes(find));
    if (!found.length) continue;
    const open = find || opened === g.key;
    if (find) { if (left <= 0) break; head(g.label); }
    else choice(list, `${open ? "▾" : "▸"} ${g.label} (${found.length})`, () => { opened = open ? null : g.key; again(); addPane.classList.add("open"); });
    if (open) for (const p of found.slice(0, find ? left : undefined)) {
      left--;
      choice(list, p.name, p.why ? null : () => act(p), p.why);
      list.lastChild.row = p;
    }
  }
  if (left <= 0) head("More: type more of the name");
}
function fillPick() {                   // the patch's parameters to pick from: by module, or found by name
  const {title, kinds, pads, page, act} = picking;
  listed(title, patchGroups(page, (kind, pad) => (pad ? pads : kinds).includes(kind)), p => act(p.bind, !!p.pad), fillPick);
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
function fillAdd() {                    // every control the patch can have, then the generator's own to copy
  const {page} = here;
  if (!page) { closePanes(); return; }
  const made = state.palette.map(g => ({key: `made ${g.source}`, label: `Copy from ${g.page}`, rows: g.widgets.map(w => ({
    name: w.kind === "container" ? w.label : `${w.label} (${w.kind.replace("_", " ")})`, from: w.id, why: g.source === page.source ? "" : w.why}))}));
  const whole = new Map(has.wholes.map(o => [o.id, {name: `${o.label}, whole: a card of ${o.count} control${o.count === 1 ? "" : "s"}`, whole: o.id}]));
  const groups = {key: "groups", label: "Groups, whole", rows: has.wholes.filter(o => o.kind === "group").map(o => whole.get(o.id))};
  const modules = patchGroups(page, () => true);
  for (const m of modules) if (m.id && whole.has(m.id)) m.rows.unshift(whole.get(m.id));
  listed(`Drag one onto the page${alone().only ? ", for this tab alone" : ""}, or touch it to add it in the middle`,
         [{key: "tray", label: "Not on this page", rows: tray(page).map(u => ({name: called(u.address), bind: u.bind, from: u.from, tab: u.tab}))}, groups, ...modules, ...made], p => { if (!lifted) add(p, [W / 2, H / 2]); }, fillAdd);
}
function add(row, centre) {
  addedFrom = new Set(widgets().map(i => i.id));
  ask({do: "add", page: here.page.id, ...(row.from ? {from: row.from} : row.whole ? {whole: row.whole} : {bind: row.bind}), centre: centre.map(Math.round),
    ...(row.tab && here.tab ? {only: here.tab.id} : alone())});       // of one tab's: on the tab shown
}
// ---- a row of Add… dragged onto the page; a finger's drag along the list scrolls it, so it lifts a row by a drag sideways
let lift = null, lifted = false;        // the row under the pointer; whether that pointer dragged it, so its click adds nothing
addPane.addEventListener("pointerdown", e => {
  lifted = false;
  const button = e.target.closest("button");
  if (addPane.filled !== fillAdd || !button || !button.row || button.disabled) return;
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
    addPane.classList.add("away");      // out of sight, not gone: it holds the pointer
  }
  lift.ghost.style.left = `${e.clientX}px`; lift.ghost.style.top = `${e.clientY}px`;
});
function put(e, cancelled) {
  if (!lift || e.pointerId !== lift.pointer) return;
  const {ghost, button} = lift, [x, y] = at(e);
  lift = null;
  addPane.classList.remove("away");
  if (!ghost) return;
  ghost.remove();
  if (cancelled || !state || !here.page || x < 0 || y < 0 || x > W || y > H) return;
  closePanes();
  add(button.row, [x, y]);
}
addPane.addEventListener("pointerup", e => put(e, false));
addPane.addEventListener("pointercancel", e => put(e, true));
addPane.addEventListener("lostpointercapture", e => put(e, true));
ebtn.addEventListener("click", () => ask("begin"));
$("edone").addEventListener("click", () => { ask("end"); leave(); });
$("earrange").addEventListener("click", () => { playing = false; render(); });
$("eplay").addEventListener("click", () => { playing = true; sel = null; closePanes(); render(); });
$("eundo").addEventListener("click", () => ask({do: "undo"}));
$("eredo").addEventListener("click", () => ask({do: "redo"}));
$("eonly").addEventListener("click", () => { only = !only; closePanes(); render(); });
$("edelete").addEventListener("click", remove);
$("eturn").addEventListener("click", turn);
$("ecopy").addEventListener("click", copy);
$("ekind").addEventListener("click", () => pane(menu, fillKind));
$("eedit").addEventListener("click", () => pane(menu, fillEdit));
$("eaddb").addEventListener("click", () => { opened = here.page && tray(here.page).length ? "tray" : null; lifted = false; pane(addPane, fillAdd); });
$("efind").addEventListener("input", () => addPane.filled());
$("epages").addEventListener("click", () => pane(menu, fillPages));
$("eregen").addEventListener("click", () => pane(menu, fillRegenerate));
$("ewarn").addEventListener("click", () => pane(menu, fillWarnings));
$("eflip").addEventListener("click", () => bar.classList.toggle("top"));
window.addEventListener("keydown", e => {
  if (!on || playing || e.target.tagName === "INPUT") return;
  const step = e.shiftKey ? 1 : grid(), move = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[e.key];
  const z = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z", y = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y";
  if (move && sel) nudge(...move);
  else if ((e.key === "Delete" || e.key === "Backspace") && sel) remove();
  else if (z || y) ask({do: y || e.shiftKey ? "redo" : "undo"});
  else if (e.key === "Escape") select(null);
  else return;
  e.preventDefault();
});
// ---- what the host says
builder.offered = may => {              // whether pages may edit: on connect, and whenever the setting changes
  document.documentElement.classList.toggle("can-edit", !!may);
  if (!may && on) leave();
};
builder.hello = h => {
  builder.offered(h.edit);
  kept = [];
  if (on || HOST && !wanted) ask("begin");      // the editor's window starts editing by itself; or back on a new socket: the turn at editing went with the old one
};
function settle() {                      // the layout held for the answer
  const drew = kept.some(m => m.layout || m.parts);
  for (const m of kept) { arranged(m); remade = remade || !m.moves; }
  kept = [];
  if (drew) for (const n of updating) n.env.update();         // the tab rows put back the page and tab shown now, not a frame on
}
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
  const done = pending.length && pending[0].n === m.n ? pending.shift() : null;
  settle();
  if (m.n < since) return;
  if (m.error) { say(m.error, m.held); if (done && done.visits) visit = null; }
  if (!m.editing) { if (on) leave(); return; }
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
