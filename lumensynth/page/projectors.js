// ---------------------------------------------------------------- the Output list (#967, #974)
// Beside the Outputs window's stage, a row for each Viewport Out and Combine (the state's "projectors":
// projector_list.py): its name, the screen its window is on, on or off, and blackout. The
// screen is a map_screen edit (null closes the window and keeps the screen); on and off is a map_on
// edit, which covers the window and a Viewport Out's feed (#976); blackout is the Output's own
// parameter. None rebuilds the patch, so they work while editing is locked. The menu
// never switches an output on by itself: a new screen for a closed window is kept by opening and closing
// it in one edit, which opens nothing. A row with no screen yet is the exception: picking one there
// opens it. The same screen menu and on/off stand on the module's own card in Parameters.
// A Viewport Out's row (mappingList's) also has its color, its output's size, solo and hide (All outputs
// only: this page's), its lock, and Edit and Test card. A click picks it, a double-click opens it.
// element({pick(id), open(id), changed(), takes(id)}) builds the list, for mapping.js to place: what a
// click and a double-click do, what to do once solo or hide has changed, and what to say of the other
// pictures an output takes. card(id) is a card's line, for parameters.js; update(state) redraws both
// (render.js).
const projectorList = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let root, on = null, state = null, opened;          // on: element()'s; opened: the patch the refusals are of (patches_opened)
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
  // a Viewport Out's own controls: {swatch, palette, size, solo, hide, lock, edit, test_card}. The focus
  // stays where it was, as with a switch
  function tools_of(id) {
    const ask = p => p.catch(() => { /* stopping */ }), row = () => mappingList.rows(state).find(r => r.id === id);
    const tool = (className, text, fn) => {
      const b = el("button", {type: "button", className: `small ${className}`, textContent: text});
      b.onmousedown = e => e.preventDefault();
      b.onclick = fn;
      return b;
    };
    const view = fn => () => { fn(id); on.changed(); update(state); };     // this page's: drawn again at once
    const param = pid => () => ask(mappingList.flip(state, id, pid));      // the rest go to the host, whose state follows
    const palette = el("div", {className: "palette", hidden: true});
    palette.append(...CFG.mapping.palette.map(c => {
      const b = tool("swatch", "", () => { palette.hidden = true; ask(mappingList.setColour(id, c)); });
      b.classList.remove("small");
      b.title = b.dataset.colour = c;
      b.style.background = c;
      return b;
    }));
    const swatch = tool("swatch", "", () => { palette.hidden = !palette.hidden; });
    swatch.classList.remove("small");
    swatch.title = "Its color: pick another from the palette";
    const out = {swatch, palette, size: el("span", {className: "dim proj-size"}), solo: tool("proj-solo all-only", "S", view(mappingList.solo)),
                 hide: tool("proj-hide all-only", "H", view(mappingList.hide)),
                 lock: tool("proj-lock", "🔓", () => ask(mappingList.lock(id, !row().locked))),
                 edit: tool("proj-edit", "E", param("edit")), test_card: tool("proj-card-on", "T", param("test_card"))};
    out.solo.title = "Solo: show only this output's viewports here (this page only: not saved)";
    out.hide.title = "Hide: leave this output's viewports out here, and out of the shading; its output is untouched (this page only: not saved)";
    out.test_card.title = "Test card: show the test card on its output in place of the picture (its test_card parameter)";
    return out;
  }
  // a line: on a card, without the name and Blackout, which the card has already
  function line_of(id, onCard) {
    const li = el(onCard ? "div" : "li", {className: onCard ? "proj-line proj-card" : "proj-line"}), select = el("select");
    li.dataset.id = id;
    select.onchange = () => {
      select.blur();                        // the arrows and Space go back to the pane and Take
      if (select.value) choose(id, select.value);
    };
    const [onLabel, shows] = switched("proj-on", "On", v => turn(id, v));
    const [darkLabel, black] = switched("proj-blackout", "Blackout", v => dark(id, v));
    const name = el("span", {className: "proj-name"}), note = el("span", {className: "proj-note"});
    li.parts = {name, select, on: shows, onLabel, darkLabel, black, note};
    if (onCard) { li.append(select, onLabel, note); return li; }
    const top = el("div", {className: "proj-row"}), below = el("div", {className: "proj-row proj-tools"});
    const takes = el("div", {className: "proj-takes dim"}), tools = line(id).kind === "combine" ? null : tools_of(id);
    Object.assign(li.parts, {tools, takes});
    top.append(...(tools ? [tools.swatch, name, tools.size] : [name]), onLabel);
    below.append(...(tools ? [tools.solo, tools.hide, tools.lock, tools.edit, tools.test_card] : []), el("span", {className: "gap"}), darkLabel);
    li.append(top, select, below, ...(tools ? [tools.palette] : []), takes, note);
    if (!tools) return li;
    const own = e => !!e.target.closest("button, select, label, .palette");      // a control's click isn't the row's
    li.onclick = e => { if (!own(e) && e.detail < 2) on.pick(id); };
    li.ondblclick = e => { if (!own(e)) on.open(id); };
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
    if (!picked) out.unshift(["", l.kind === "none" ? "No screen: choose one" : "Choose a screen", true]);
    return [out, picked];
  }
  // what pressing a line's On would do, in words
  function onTitle(l) {
    const shows = l.kind === "window", feed = l.feed;
    if (!shows && !feed) return "Pick a screen first";
    if (l.on) return shows && feed ? `Off: its window closes, the screen kept, and it stops sending over ${feed}`
      : shows ? "Off: its screen goes dark, and it keeps it" : `Off: it stops sending over ${feed}`;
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
    p.darkLabel.title = "Its picture black, still sent and still on its screen (its blackout parameter)";
    const note = refused.get(l.id) || l.note;
    setText(p.note, note);
    p.note.title = note;
    li.classList.toggle("on", l.on || l.partly);
  }
  function drawRow(li, r, drawn) {          // a Viewport Out's row: r, mappingList's
    const {tools: t, takes} = li.parts, says = on.takes(r.id);
    li.title = `${r.name}: click to pick it, double-click to open it`;
    li.classList.toggle("selected", r.selected);
    li.classList.toggle("off", !drawn);     // hidden, or another solo
    t.swatch.style.background = r.colour;
    for (const b of t.palette.children) b.classList.toggle("current", b.dataset.colour === r.colour);
    setText(t.size, r.size);
    for (const [b, is] of [[t.solo, r.solo], [t.hide, r.hidden], [t.lock, r.locked], [t.edit, r.edit && r.fitted], [t.test_card, r.test_card]]) {
      b.classList.toggle("on", is);
      b.setAttribute("aria-pressed", String(is));
    }
    setText(t.lock, r.locked ? "🔒" : "🔓");
    setTitle(t.lock, r.locked ? "Locked: nothing here moves or changes it. Click to unlock it (saved in the patch)"
             : "Lock it: nothing in this window moves or changes it; OSC and controllers still do (saved in the patch)");
    t.edit.disabled = !r.fitted;
    setTitle(t.edit, r.fitted ? "Edit: draw the outlines and handles on its output (its edit parameter)"
             : "No outlines to edit: it is drawn straight (Fit to a surface is off)");
    setText(takes, says);
    setTitle(takes, says && "Its surfaces taking another picture aren't drawn here: pick that picture above to see them");
  }
  function update(s) {
    state = s;
    if (!root || !s) return;
    if (s.patches_opened !== opened) { opened = s.patches_opened; refused.clear(); }
    const lines = s.projectors || [], outs = new Map(mappingList.rows(s).map(r => [r.id, r])), drawn = mappingList.drawn(s);
    for (const [id, li] of cards) { const l = line(id); if (l) draw(li, l); else cards.delete(id); }
    for (const [id, li] of rows) if (!lines.some(l => l.id === id)) { li.remove(); rows.delete(id); refused.delete(id); }
    lines.forEach((l, i) => {
      if (!rows.has(l.id)) rows.set(l.id, line_of(l.id, false));
      const li = rows.get(l.id);
      if (root.children[i] !== li) root.insertBefore(li, root.children[i] || null);     // moved only when it has to
      draw(li, l);
      if (li.parts.tools && outs.has(l.id)) drawRow(li, outs.get(l.id), drawn.includes(l.id));
    });
  }
  function card(id) {
    cards.set(id, line_of(id, true));       // the cards are made again as the patch's boxes change
    return cards.get(id);
  }
  function element(hooks) {
    on = hooks;
    root = el("ul", {className: "proj-list"});
    root.setAttribute("aria-label", "Output list");
    return root;
  }
  return {element, card, update};
})();
