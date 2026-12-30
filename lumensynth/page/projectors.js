// ---------------------------------------------------------------- the projector list (#967)
// At the top of the Mapping pane, one line for each Mapping and Combine (the state's "projectors":
// projector_list.py): its name, the screen its projector window is on, on or off, and blackout. The
// screen is a map_screen edit (null closes the window and keeps the screen); on and off is a map_on
// edit, which covers the window and a Viewport Out's feed (#976); blackout is the Output's own
// parameter. None rebuilds the patch, so they work while editing is locked. The menu never switches a
// projector on by itself: a new screen for a closed window is kept by opening and closing it in one
// edit, which opens nothing. A line with no projector yet, and not off, is the exception: picking a
// screen there opens it.
// The same screen menu and on/off stand on the module's own card in Parameters.
// element() builds the list, for mapping.js to place, and card(id) a card's line, for
// parameters.js; update(state) redraws both (render.js).
const projectorList = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let root, state = null, opened;          // opened: the patch the refusals are of (patches_opened)
  const rows = new Map();                   // id -> its line in the list, with .parts
  const cards = new Map();                  // id -> its line on the module's card, the same
  const refused = new Map();                // id -> why its last change didn't apply

  const param = (id, pid) => CFG.control.param.replace("{instance}", id).replace("{param}", pid);
  const screenOf = n => state.projector_screens.find(s => String(s.n) === n);
  const fields = ({name, x, y, width, height}) => ({name, x, y, width, height});
  const line = id => state.projectors.find(l => l.id === id);

  // a change's answer. One that applied shows on its line at once (`now`, the line's new values),
  // and the next change goes by it, without waiting for the next poll; why one didn't apply stays
  // on the line until one does
  async function said(id, sent, now) {
    const r = await sent;
    if (r.ok) {
      refused.delete(id);
      Object.assign(line(id) || {}, now);
    } else refused.set(id, r.error || "That can't be done now");
    update(state);
  }
  const windows = (id, now, ...screens) =>
    said(id, api("/api/edit", {edits: screens.map(screen => ({op: "map_screen", id, screen}))}), now);

  // what a line's On reads once its window and feed are so, ahead of the next poll (as
  // projector_list.py says it)
  function switches(l, screened, window, off) {
    const has = [...(screened ? [window] : []), ...(l.feed ? [!off] : [])];
    const on = has.length > 0 && has.every(Boolean);
    return {window, off, on, partly: !on && has.some(Boolean)};
  }
  function choose(id, value) {
    const l = line(id), screen = value === "window" ? {} : fields(screenOf(value));
    const open = l.window || (l.kind === "none" && !l.off);
    const now = {kind: "window", ...switches(l, true, open, l.off), stored: screen,
                 screen: value === "window" ? null : Number(value), in_window: value === "window", missing: null};
    return windows(id, now, ...(open ? [screen] : [screen, null]));
  }
  function turn(id, on) {
    const l = line(id), screened = l.kind === "window";
    return said(id, api("/api/edit", {edits: [{op: "map_on", id, on}]}), switches(l, screened, on && screened, !on));
  }
  const dark = (id, on) => said(id, send(param(id, "blackout"), on ? 1 : 0), {blackout: on});

  // a switch with its word; a press leaves the focus where it was, so Space stays Take
  function switched(className, text, fn) {
    const label = el("label", {className}), box = el("input", {type: "checkbox"});
    label.onmousedown = e => e.preventDefault();
    box.onchange = () => fn(box.checked);
    label.append(box, text);
    return [label, box];
  }
  // a line: on a card, without the name and Blackout, which the card has already
  function line_of(id, onCard) {
    const li = el(onCard ? "div" : "li", {className: onCard ? "proj-line proj-card" : "proj-line"}), select = el("select");
    li.dataset.id = id;
    select.onchange = () => {
      select.blur();                        // the arrows and Space go back to the pane and Take
      if (select.value) choose(id, select.value);
    };
    const [onLabel, on] = switched("proj-on", "On", v => turn(id, v));
    const [darkLabel, black] = switched("proj-blackout", "Blackout", v => dark(id, v));
    const name = el("span", {className: "proj-name"}), note = el("span", {className: "proj-note"});
    li.append(...(onCard ? [select, onLabel, note] : [name, select, onLabel, darkLabel, note]));
    li.parts = {name, select, on, onLabel, darkLabel, black, note};
    return li;
  }

  // the menu's choices for a line: [[value, text, disabled]], and the one picked. A screen's name
  // comes last: the menu is narrow, and its number and size are what tell it from the others
  function choices(l) {
    const out = (state.projector_screens || []).map(s => [String(s.n), `${s.n}: ${s.width} × ${s.height}, `
                                                          + (s.app ? "MagicLumenSynth is on it, " : "") + s.name, false]);
    out.push(["window", "In a window", false]);
    if (l.missing) out.push(["missing", l.missing, true]);
    const picked = l.missing ? "missing" : l.in_window ? "window" : l.screen ? String(l.screen) : "";
    if (!picked) out.unshift(["", l.kind === "none" ? "No projector: choose a screen" : "Choose a screen", true]);
    return [out, picked];
  }
  // what pressing a line's On would do, in words
  function onTitle(l) {
    const shows = l.kind === "window", feed = l.feed;
    if (!shows && !feed) return "Pick a screen first";
    if (l.on) return shows && feed ? `Off: its window closes, the screen kept, and it stops sending over ${feed}`
      : shows ? "Off: the projector goes dark and keeps its screen" : `Off: it stops sending over ${feed}`;
    return shows && feed ? `On: it shows on its screen and sends over ${feed}`
      : shows ? "On: it shows on its screen again" : `On: it sends over ${feed} again`;
  }
  function draw(li, l) {
    const p = li.parts, [options, picked] = choices(l), sig = JSON.stringify(options);
    setText(p.name, l.name);
    p.name.title = l.name;
    if (p.select.dataset.sig !== sig) {
      p.select.dataset.sig = sig;
      p.select.replaceChildren(...options.map(([value, text, disabled]) => Object.assign(new Option(text, value), {disabled})));
    }
    if (p.select.value !== picked) p.select.value = picked;
    p.select.title = options.find(([value]) => value === picked)?.[1] || "";     // whole, where it is cut off
    p.select.setAttribute("aria-label", `${l.name}'s screen`);
    p.on.checked = l.on;
    p.on.indeterminate = l.partly;          // only its window, or only its feed: a press turns both on
    p.on.disabled = l.kind === "none" && !l.feed;
    p.onLabel.title = onTitle(l);
    p.black.checked = l.blackout;
    p.darkLabel.title = "Its picture black, the projector still showing";
    const note = refused.get(l.id) || l.note;
    setText(p.note, note);
    p.note.title = note;
    li.classList.toggle("on", l.on || l.partly);
  }
  function update(s) {
    state = s;
    if (!root || !s) return;
    if (s.patches_opened !== opened) { opened = s.patches_opened; refused.clear(); }
    const lines = s.projectors || [];
    for (const [id, li] of cards) { const l = line(id); if (l) draw(li, l); else cards.delete(id); }
    for (const [id, li] of rows) if (!lines.some(l => l.id === id)) { li.remove(); rows.delete(id); refused.delete(id); }
    lines.forEach((l, i) => {
      if (!rows.has(l.id)) rows.set(l.id, line_of(l.id, false));
      const li = rows.get(l.id);
      if (root.children[i] !== li) root.insertBefore(li, root.children[i] || null);     // moved only when it has to
      draw(li, l);
    });
  }
  function card(id) {
    cards.set(id, line_of(id, true));       // the cards are made again as the patch's boxes change
    return cards.get(id);
  }
  function element() {
    root = el("ul", {className: "proj-list"});
    root.setAttribute("aria-label", "Output list");
    return root;
  }
  return {element, card, update};
})();
