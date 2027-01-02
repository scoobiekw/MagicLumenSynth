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
// Each row also picks its output's picture and removes it, and after them comes a row for each Output that
// sends the whole picture (the state's "other_outputs"): where it sends, and a Full Screen's own On (#975).
// + Add output adds a Viewport Out for a screen or a feed (POST /api/output/add). Adding, removing and
// another picture rebuild the patch, so they wait while editing is locked, and a line says so.
// element({pick(id), open(id), changed(), takes(id), shown()}) builds {list, add, state}, for mapping.js to
// place: the list, the menu that adds one, and the line about the lock or the last refusal. The hooks: what
// a click and a double-click do, what to do once solo or hide has changed, what to say of the other pictures
// an output takes, and the [id, port] of the picture shown, or null. card(id) is a card's line, for
// parameters.js; update(state) redraws both (render.js).
const projectorList = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let root, on = null, state = null, opened;          // on: element()'s; opened: the patch the refusals are of (patches_opened)
  const rows = new Map();                   // id -> its line in the list, with .parts
  const cards = new Map();                  // id -> its line on the module's card, the same
  const refused = new Map();                // id -> why its last change didn't apply
  const plain = new Map();                  // id -> the row of an Output that sends the whole picture
  let adder, lockLine, lockWords, unlock, failed = "";    // + Add output; the line under it, and why the last one wasn't added

  const param = (id, pid) => CFG.control.param.replace("{instance}", id).replace("{param}", pid);
  const screenOf = n => state.projector_screens.find(s => String(s.n) === n);
  const fields = ({name, x, y, width, height}) => ({name, x, y, width, height});
  const line = id => state.projectors.find(l => l.id === id) || (state.other_outputs || []).find(o => o.id === id);
  const changes = new Map();                // id -> {word: hostWord(), now: the new values its line shows until the host's word is fresh}

  // a change's answer. One that applied shows on its line at once (`now`, the line's new values),
  // and the next change goes by it, without waiting for the next poll; why one didn't apply stays
  // on the line until one does
  async function said(id, sent, now) {
    const change = changes.get(id) || {word: hostWord(), now: {}};
    changes.set(id, change);
    const r = await change.word.tell(sent);
    if (r.ok) {
      refused.delete(id);
      Object.assign(change.now, now);
    } else refused.set(id, r.error || "That can't be done now");
    update(state);
  }
  const windows = (id, now, ...screens) =>
    said(id, outputsEdit(screens.map(screen => ({op: "map_screen", id, screen}))), now);

  // what a line's On reads once its window and feed are so, ahead of the next poll (as
  // projector_list.py says it)
  function switches(l, screened, window, off) {
    const has = [...(screened ? [window] : []), ...(l.feed ? [!off] : [])];
    const on = has.length > 0 && has.every(Boolean);
    return {window, off, on, partly: !on && has.some(Boolean)};
  }
  // the output takes the size of its screen, [w, h] px (outputTakesSize)
  const takeSize = (id, size) => said(id, outputTakesSize(id, size), {});
  async function choose(id, value) {
    const to = value === "window" ? null : screenOf(value), inst = state.instances.find(i => i.id === id);
    if (to && outputUnsized(inst)) await outputTakesSize(id, [to.width, to.height]);     // refused (locked): it keeps its size
    const l = line(id), screen = value === "window" ? {} : fields(screenOf(value));
    const open = l.window || (l.kind === "none" && !l.off);
    const now = {kind: "window", ...switches(l, true, open, l.off), stored: screen,
                 screen: value === "window" ? null : Number(value), in_window: value === "window", missing: null};
    return windows(id, now, ...(open ? [screen] : [screen, null]));
  }
  function turn(id, on) {
    const l = line(id), screened = l.kind === "window";
    return said(id, outputsEdit([{op: "map_on", id, on}]), switches(l, screened, on && screened, !on));
  }
  // ---- what rebuilds the patch: adding, removing and the picture (#975)
  const locked = () => !!(state.edit_lock && state.edit_lock.locked);
  const rebuild = (id, edits) => said(id, outputsEdit(edits), {});
  const remove = id => rebuild(id, [{op: "remove_instance", id}]);
  // a Full Screen made a Viewport Out on the same display, to be placed on the canvas; picked once it is there
  async function place(id) {
    const r = await api("/api/output/place", {id});
    if (r.ok) await mappingList.select(r.id, null, false);
    else refused.set(id, r.error || "That can't be done now");
    update(state);
  }
  async function add(value) {
    const picture = on.shown() || (outputPictures(state)[0] || {}).from;
    if (!picture) failed = "There is no picture to show yet: add a source in the node graph first";
    else {
      const [over, n] = value.split(" "), body = {picture, over};
      if (over === "screen") body.screen = n ? fields(screenOf(n)) : {};
      const r = await api("/api/output/add", body);
      failed = r.ok ? "" : r.error || "That can't be done now";
      if (r.ok) {
        if (over !== "screen") mapWizard.shut(r.id);       // it needs no screen, so no guide to one
        await mappingList.select(r.id, null, false);
      }
    }
    update(state);
  }
  // where a new output can go: [[value, text]]
  function places() {
    const screens = state.projector_error ? [] : [...(state.projector_screens || []).map(s => [`screen ${s.n}`,
      `On screen ${s.n}: ${s.width} × ${s.height}, ${s.app ? "MagicLumenSynth is on it, " : ""}${s.name}`]), ["screen", "In a window"]];
    return [...screens, ...Object.entries(CFG.mapping.feeds).map(([over, name]) => [over, `Over ${name}`])];
  }
  function options(select, all, picked) {   // fill a menu: [[value, text, disabled]], made again only when they change
    const sig = JSON.stringify(all);
    if (select.dataset.sig !== sig) {
      select.dataset.sig = sig;
      select.replaceChildren(...all.map(([value, textContent, disabled]) => el("option", {value, textContent, disabled: !!disabled})));
    }
    if (select.value !== picked) select.value = picked;
  }
  // an output's picture menu and its remove button: {picture, remove}. draw() is given the input they are for
  function changers(id) {
    const picture = el("select", {className: "proj-picture"}), b = el("button", {type: "button", className: "small proj-remove", textContent: "✕"});
    picture.onchange = () => {
      picture.blur();
      if (picture.value) rebuild(id, [{op: "add_wire", from: JSON.parse(picture.value), to: [id, picture.dataset.port]}]);
    };
    b.onmousedown = e => e.preventDefault();
    b.onclick = () => remove(id);
    return {picture, remove: b};
  }
  function drawChangers({picture, remove}, name, id, port, kept, held) {      // kept: the padlock is on; held: more pictures than this
    const wires = (state.graph && state.graph.wires) || [], wire = wires.find(w => w.to[0] === id && w.to[1] === port);
    const all = outputPictures(state, wire ? wire.from : null).filter(o => o.from[0] !== id).map(o => [o.value, o.label, false]);
    if (!wire) all.unshift(["", all.length ? "No picture: choose one" : "No picture", true]);
    options(picture, all, wire ? JSON.stringify([...wire.from]) : "");
    picture.dataset.port = port;
    picture.setAttribute("aria-label", `${name}'s picture`);
    const why = locked() ? state.edit_lock.why : kept ? "Locked: open its padlock first" : "";
    picture.disabled = remove.disabled = !!why;
    setTitle(picture, why || (held ? "The picture its first surface shows; its other surfaces keep theirs" : "The picture it shows"));
    remove.setAttribute("aria-label", `Remove ${name}`);
    setTitle(remove, why || "Remove this output. Undo brings it back as it was");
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
  // a line: on a card, without the name and Blackout, which the card has already. combine: a Combine's, as the
  // line itself says: a new output's line can come before its instance does
  function line_of(id, onCard, combine) {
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
    const takes = el("div", {className: "proj-takes dim"}), tools = combine ? null : tools_of(id), change = changers(id);
    Object.assign(li.parts, {tools, takes, change});
    top.append(...(tools ? [tools.swatch, name, tools.size] : [name]), onLabel);
    below.append(...(tools ? [tools.solo, tools.hide, tools.lock, tools.edit, tools.test_card] : []), el("span", {className: "gap"}), darkLabel);
    const feed = el("div", {className: "proj-row"});         // a Combine's pictures are its tiles': no menu
    feed.append(...(tools ? [change.picture] : [el("span", {className: "gap"})]), change.remove);
    li.append(top, select, feed, below, ...(tools ? [tools.palette] : []), takes, note);
    if (!tools) return li;
    const own = e => !!e.target.closest("button, select, label, .palette");      // a control's click isn't the row's
    li.onclick = e => { if (!own(e) && e.detail < 2) on.pick(id); };
    li.ondblclick = e => { if (!own(e)) on.open(id); };
    return li;
  }

  // the row of an Output that sends the whole picture: its name, a Full Screen's On, where it sends, its picture
  function plain_of(id, hasOn) {
    const li = el("li", {className: "proj-other"}), name = el("span", {className: "proj-name"}), note = el("span", {className: "proj-note"});
    const to = el("span", {className: "dim proj-to"}), change = changers(id);
    const [onLabel, shows] = switched("proj-on", "On", v => said(id, send(param(id, "on"), v ? 1 : 0), {on: v}));
    const placer = el("button", {type: "button", className: "small proj-place", textContent: "Place on canvas"});
    placer.onmousedown = e => e.preventDefault();
    placer.onclick = () => place(id);
    li.dataset.id = id;
    li.parts = {name, to, on: shows, note, change, placer};
    const top = el("div", {className: "proj-row"}), below = el("div", {className: "proj-row"});
    top.append(name, ...(hasOn ? [onLabel] : []));
    below.append(change.picture, change.remove);
    li.append(top, to, below, ...(hasOn ? [placer] : []), note);
    li.onclick = e => { if (!e.target.closest("button, select, label")) selectBox({instance: id}); };
    return li;
  }
  function drawPlain(li, o) {
    const p = li.parts;
    setText(p.name, o.name);
    setTitle(p.name, `${o.name}: sends the whole picture. Click to find it in the node graph and Parameters`);
    setText(p.to, o.to);
    setTitle(p.to, o.to);
    p.on.checked = !!o.on;
    setText(p.note, refused.get(o.id) || o.note);
    setTitle(p.note, p.note.textContent);
    li.classList.toggle("on", !!o.on);
    p.placer.hidden = !!o.placed;           // it shows a Viewport Out's picture: that one's row places it
    p.placer.disabled = locked();
    setTitle(p.placer, locked() ? state.edit_lock.why : "Choose which part of the canvas this screen shows: a Viewport Out takes its place, "
             + "on the same screen, filling it with no black bars. Undo brings the Full Screen back");
    drawChangers(p.change, o.name, o.id, "picture", false, false);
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
    drawChangers(li.parts.change, r.name, r.id, `picture${r.inputs[0] || 1}`, r.locked, r.inputs.length > 1);
  }
  function update(s) {
    state = s;
    if (!root || !s) return;
    if (s.patches_opened !== opened) { opened = s.patches_opened; refused.clear(); changes.clear(); failed = ""; }
    for (const [id, {word, now}] of changes) if (word.fresh()) changes.delete(id); else Object.assign(line(id) || {}, now);
    const lines = s.projectors || [], outs = new Map(mappingList.rows(s).map(r => [r.id, r])), drawn = mappingList.drawn(s);
    for (const [id, li] of cards) { const l = line(id); if (l) draw(li, l); else cards.delete(id); }
    for (const [id, li] of rows) if (!lines.some(l => l.id === id)) { li.remove(); rows.delete(id); refused.delete(id); }
    lines.forEach((l, i) => {
      if (!rows.has(l.id)) rows.set(l.id, line_of(l.id, false, l.combine));
      const li = rows.get(l.id);
      if (root.children[i] !== li) root.insertBefore(li, root.children[i] || null);     // moved only when it has to
      draw(li, l);
      if (li.parts.tools && outs.has(l.id)) drawRow(li, outs.get(l.id), drawn.includes(l.id));
      else drawChangers(li.parts.change, l.name, l.id, "picture1", false, false);
    });
    const whole = s.other_outputs || [];
    for (const [id, li] of plain) if (!whole.some(o => o.id === id)) { li.remove(); plain.delete(id); refused.delete(id); }
    whole.forEach((o, i) => {
      if (!plain.has(o.id)) plain.set(o.id, plain_of(o.id, o.on !== null));
      const li = plain.get(o.id), at = lines.length + i;
      if (root.children[at] !== li) root.insertBefore(li, root.children[at] || null);
      drawPlain(li, o);
    });
    options(adder, [["", "+ Add output", true], ...places()], "");
    adder.disabled = locked();
    setTitle(adder, locked() ? s.edit_lock.why : "Add an output of the picture shown, at its screen's resolution, on the next free place");
    setText(lockWords, locked() ? `Editing is locked while ${s.edit_lock.on_air.join(", ")} is on air: adding, removing and pictures wait` : failed);
    setHidden(unlock, !locked());
    setHidden(lockLine, !lockWords.textContent);
  }
  function card(id) {
    cards.set(id, line_of(id, true));       // the cards are made again as the patch's boxes change
    return cards.get(id);
  }
  function element(hooks) {
    on = hooks;
    root = el("ul", {className: "proj-list"});
    root.setAttribute("aria-label", "Output list");
    adder = el("select", {className: "small proj-add"});
    adder.setAttribute("aria-label", "Add output");
    adder.onchange = () => { const value = adder.value; adder.value = ""; adder.blur(); if (value) add(value); };
    lockLine = el("div", {className: "proj-state", hidden: true});
    lockWords = el("span");
    unlock = el("button", {type: "button", className: "small", textContent: "Unlock editing"});
    unlock.onclick = () => api("/api/edit_lock", {locked: false}).then(r => { if (r.ok) { state.edit_lock = r.edit_lock; update(state); } });
    lockLine.append(lockWords, unlock);
    return {list: root, add: adder, state: lockLine};
  }
  return {element, card, update, takeSize};
})();
