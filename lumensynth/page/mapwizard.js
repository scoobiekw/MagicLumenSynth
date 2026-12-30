// ---------------------------------------------------------------- the projector wizard (MagicLumenSynth#963)
// The guide: a strip of steps in the Outputs window, under the lines that say where you are (Picture,
// Screen, Aim, Fit, Done), for someone putting a Mapping on a projector for the first time. Which
// step shows comes from the patch (a picture wired in, a screen asked for, the test card on), so
// closing it loses nothing; Back and Next only move among the steps the patch allows. It shows by
// itself while the Mapping has no picture or no screen, and stays while it is being used; otherwise
// its Guide button brings it back. Nothing changes until a button is pressed, and each button says
// under its name what that does to the wall. Its edits are the ordinary ones (add_instance,
// add_wire, map_screen, the Test card and Edit parameters), so the on-air edit lock applies. What
// it remembers (closed, the step gone to) is this window's, not the patch's, and goes when another
// patch is opened.
// element(pane) builds it, for mapping.js to place; update(state, the Mapping instance or null)
// redraws it. pane (mapping.js's): screenOf(inst), boxName(id), view(), output() and blend().
const mapWizard = (() => {
  const STEPS = ["Picture", "Screen", "Aim", "Fit", "Done"];
  const SAME = "wall unchanged", NOW = "changes the wall now", NOT_YET = "not on a screen yet";
  const NUMBERS = "numbers on all screens, 3 s";
  let pane, root, state = null, inst = null, drawn = "", problem = "", busy = false;
  let opened = null;          // the state's patches_opened: another patch opened, and the memory below goes
  let at = "";                // the Mapping shown: another one, and the last refusal goes
  let adding = null;          // the Mapping after which one more is being set up (step 1, nothing added yet)
  let waiting = null;         // a Mapping just added, not in the state yet: {id, until}
  const went = new Map();     // Mapping id ("": no Mapping) -> the step Back, Next or a button went to
  const used = new Set(), closed = new Set();
  const elsewhere = new Set();    // Mappings whose picture reaches the projector without a window of ours
  const picked = new Map();       // "id/picture" or "id/screen" -> the list's choice

  const key = () => (inst ? inst.id : "");
  const mappings = () => state.instances.filter(i => i.mapping);
  const graph = () => state.graph || {instances: [], wires: [], groups: []};
  const param = (i, pid) => i.params.find(p => p.id === pid);
  const isOn = pid => !!(inst && param(inst, pid) && param(inst, pid).value);
  const surfaces = () => inst.mapping.mapping.surfaces || [];
  const fitted = i => i.mapping.mapping.fit !== false;     // Fit to a surface (#973): the Fit step needs it
  const asked = i => !!(i.mapping.mapping.screen && i.mapping.mapping.screen.window);
  const own = i => (i.output && i.output.projector) || null;
  // the wire feeding a surface of the Mapping (any of its picture inputs, with no surfaces), or undefined
  function pictureWire(of = inst) {
    const all = of.mapping.mapping.surfaces || [];
    const list = fitted(of) ? all : all.slice(0, 1);        // off, its first surface alone is drawn
    const takes = w => (list.length ? list.some(s => w.to[1] === `picture${s.input}`) : /^picture\d+$/.test(w.to[1]));
    return graph().wires.find(w => w.to[0] === of.id && takes(w));
  }
  // on a screen or in a window: showing, or asked for and not refused
  const hasScreen = i => pane.screenOf(i).live || (asked(i) && !(own(i) && own(i).error));
  function step() {
    if (!inst || adding) return 1;
    const most = !pictureWire() ? 1 : !hasScreen(inst) && !elsewhere.has(inst.id) ? 2 : 5;    // the furthest the patch allows
    const patched = most < 5 ? most : isOn("test_card") ? 4 : 3;
    return went.has(inst.id) ? Math.min(went.get(inst.id), most) : patched;
  }
  function shows() {
    if (adding || waiting) return true;
    if (closed.has(key())) return false;
    return used.has(key()) || !inst || !pictureWire() || !hasScreen(inst);
  }

  // ---- the pictures and screens to pick from
  // what a Mapping can be fed: Video Out's picture first, then each box that makes a picture and
  // each Group's picture output, as the node graph shows them: {value, from: [id, port], label}
  function pictures() {
    const {instances = [], wires = [], groups = []} = graph(), out = [];
    const grouped = new Set(groups.flatMap(g => g.members));
    const add = (from, label, video) => out.push({value: JSON.stringify(from), from, label, video: !!video});
    for (const b of instances)
      if (b.module === "video_out" && wires.some(w => w.to[0] === b.id && w.to[1] === "picture")) add([b.id, "picture"], `${b.name}'s picture`, true);
    for (const b of instances) {
      const port = !grouped.has(b.id) && b.category !== "Outputs" && b.outputs.find(p => p.kind === "picture");
      if (port) add([b.id, port.id], b.name);
    }
    for (const g of groups) {
      const made = g.outputs.filter(p => p.kind === "picture");
      for (const p of made) add(p.port, made.length > 1 ? `${g.name}, ${p.name}` : g.name);
    }
    const now = inst && !adding && pictureWire();       // wired in from somewhere else: listed too
    if (now && !out.some(o => o.from[0] === now.from[0] && o.from[1] === now.from[1])) add(now.from, pane.boxName(now.from[0]));
    return out;
  }
  function choice(what, values, otherwise) {
    const was = picked.get(`${adding ? "+" : key()}/${what}`);
    return values.includes(was) ? was : otherwise;
  }
  const taken = n => mappings().find(m => m.id !== inst.id && own(m) && own(m).showing && own(m).number === n);
  // the screen step's list: [the screens, the one picked (or undefined), the one this Mapping's window is on (0: none)]
  function screenPick() {
    const screens = state.projector_screens || [], here = own(inst) && own(inst).showing ? own(inst).number : 0;
    const stored = inst.mapping.mapping.screen;
    const best = screens.find(s => s.n === here)
      || screens.find(s => stored && ["x", "y", "width", "height"].every(k => s[k] === stored[k]))
      || screens.find(s => !s.app && !taken(s.n)) || screens.find(s => !s.app)
      || screens.find(s => s.x || s.y) || screens[0];       // two of one name both read as the app's: not the primary
    const value = choice("screen", screens.map(s => String(s.n)), best && String(best.n));
    return [screens, screens.find(s => String(s.n) === value), here];
  }

  // ---- what each step says, and its buttons
  // v: {say: [lines], warn: [lines], select: {what, label, options: [[value, text]], value} | null,
  // buttons: [{act, text, tag, primary?, disabled?}]}. wall: what a press that changes the picture
  // does to the wall now
  const STEP = [
    function picture(v, wall) {
      const list = pictures(), target = adding || !inst ? null : inst;      // null: a Mapping to be added
      const now = target && pictureWire();
      const wired = now && list.find(o => o.from[0] === now.from[0] && o.from[1] === now.from[1]);
      const locked = !!(state.edit_lock && state.edit_lock.locked);
      const does = target ? `wire it into ${target.name}` : "add a Viewport Out (the box that feeds one projector) and wire the picture into it";
      if (locked) {
        v.warn.push(`Editing is locked while ${state.edit_lock.on_air.join(", ")} is on air, so nothing can be added or wired. `
                    + "Press Unlock editing first.");
        v.buttons.push({act: "unlock", text: "Unlock editing", tag: SAME, primary: true});
      }
      if (!list.length) {
        v.say.push("This patch has no picture to show yet. Press Add a Pattern and use it for one to start with, or add your "
                   + "own first: right-click the node graph and look under Sources.");
        v.buttons.push({act: "pattern", text: "Add a Pattern and use it", tag: target ? wall : NOT_YET, primary: !locked, disabled: locked});
      } else {
        const value = choice("picture", list.map(o => o.value), (wired || list[0]).value);
        const video = !wired && list[0].video ? `${list[0].label} is picked for you. ` : "";
        v.say.push(wired ? `${target.name} has ${wired.label} wired in. Press Next: the screen to keep it, or pick another and `
                           + "press Use this picture."
                   : `${adding ? "One more projector. What should it show?" : "What should the projector show?"} ${video}`
                     + `Press Use this picture to ${does}.`);
        v.select = {what: "picture", label: "Picture", options: list.map(o => [o.value, o.label]), value};
        const kept = wired && value === wired.value;
        v.buttons.push({act: "use", text: "Use this picture", tag: target ? wall : NOT_YET, primary: !kept && !locked,
                        disabled: kept || locked});
        if (wired) v.buttons.push({act: "next", text: "Next: the screen", tag: SAME, primary: kept});
      }
    },
    function screen(v) {
      const on = pane.screenOf(inst), win = own(inst), has = hasScreen(inst);
      const next = primary => v.buttons.push({act: "next", text: "Next: aim", tag: SAME, primary});
      if (state.projector_error) {
        v.say.push(`${state.projector_error}. If ${inst.name}'s picture reaches the projector another way `
                   + `(${inst.sends_over || "sent with Send over, in Parameters,"} into other software), `
                   + "press It's on the projector: next.");
        v.buttons.push({act: "elsewhere", text: "It's on the projector: next", tag: SAME, primary: true});
        return;
      }
      if (on.live && !(win && win.showing)) {          // through a Combine or a Full Screen
        v.say.push(`${inst.name} is already ${on.at[0].toLowerCase()}${on.at.slice(1)}. There is nothing to open here.`);
        next(true);
        return;
      }
      const [screens, pick, here] = screenPick();
      if (!screens.length) {
        v.say.push("Looking for screens…");
        return;
      }
      v.say.push(here ? `${inst.name} is on screen ${here}. Press Next, or pick another screen to move it there.`
                 : win && win.showing ? `${inst.name} is in a window, not on a projector. Pick the projector's screen to move it there.`
                 : `Which screen is the projector? Pick it, then press Open on screen: ${inst.name} fills that whole screen. `
                   + "Not sure which is which? Press Identify screens.");
      v.select = {what: "screen", label: "Screen", value: pick && String(pick.n), options: screens.map(s => [String(s.n),
        `${s.n}: ${s.name}, ${s.width} × ${s.height}`
        + (s.app ? " (MagicLumenSynth is on it)" : taken(s.n) ? ` (${taken(s.n).name} is on it)` : "")])};
      if (screens.length === 1)
        v.warn.push("There is only one screen. Plug the projector in and set Windows to extend the desktop "
                    + "(Windows key + P, then Extend): it then shows up here.");
      if (pick && pick.app && here !== pick.n)
        v.warn.push("MagicLumenSynth is on that screen: the picture would cover it. To get it back, click the picture and press Esc.");
      if (win && win.error) v.warn.push(`It didn't open: ${win.error}`);
      v.buttons.push({act: "identify", text: "Identify screens", tag: NUMBERS});
      const there = !!pick && here === pick.n;
      if (!there) v.buttons.push({act: "open", text: `${asked(inst) ? "Move to" : "Open on"} screen ${pick.n}`, tag: NOW, primary: true});
      if (asked(inst)) v.buttons.push({act: "shut", text: "Close the projector window", tag: NOW});
      if (has) next(there);
    },
    function aim(v, wall) {
      const card = isOn("test_card");
      const until = "until the card covers the wall or object you are projecting onto and its lines are sharp";
      v.say.push(card ? `The test card is on the wall. Move and focus the projector ${until}. Then press Next: fit the corners.`
                 : `Aim the projector. Press Show test card, then move and focus the projector ${until}. Roughly is enough: `
                   + "the next step places the corners.");
      if (!card) v.buttons.push({act: "card", text: "Show test card", tag: wall, primary: true});
      // it turns Fit to a surface on: the wall changes only if the patch holds a warp it wasn't drawing
      const turns = !fitted(inst) && !inst.mapping.locked;
      v.buttons.push({act: "next", text: "Next: fit the corners", tag: turns && inst.mapping.fit_changes ? wall : SAME, primary: card});
    },
    function fit(v, wall) {
      v.say.push("Drag the round handles at the four corners, in the picture below, until the edges on the wall sit where you "
                 + `want them. Watch the wall: every drag shows there at once. ${MAC ? "Cmd" : "Ctrl"}+Z undoes one.`
                 + (surfaces().length > 1 ? " Do each surface in turn." : ""));
      if (inst.mapping.locked) {
        v.warn.push(`${inst.name} is locked, so nothing can be dragged. Press Unlock ${inst.name} first.`);
        v.buttons.push({act: "free", text: `Unlock ${inst.name}`, tag: SAME});
      } else if (!fitted(inst)) {
        v.warn.push(`Fit to a surface is off, so there are no corners to drag.`);
        v.buttons.push({act: "fit", text: "Turn on Fit to a surface", tag: inst.mapping.fit_changes ? wall : SAME});
      } else if (!surfaces().length) v.warn.push(`${inst.name} has no surfaces: press Add under the surface list.`);
      if (pane.view() === "all") v.warn.push(`The corners to drag are in ${inst.name}'s own view: double-click it below.`);
      else if (pane.view() !== "to") v.warn.push("Press Output above: the corners to drag are there.");
      if (!isOn("test_card")) {
        v.warn.push("The test card is off.");
        v.buttons.push({act: "card", text: "Show test card", tag: wall});
      }
      v.buttons.push({act: "next", text: "The corners fit: next", tag: SAME, primary: true});
    },
    function done(v, wall) {
      const aids = isOn("test_card") || isOn("edit");
      v.say.push(aids ? "Finish turns off the test card and outlines, so the wall shows your picture. Another projector turns "
                        + "them off too, then sets up the next one."
                 : "Done: the wall shows your picture. Press Finish, or set up another projector.");
      if (mappings().length > 1 && fitted(inst)) {
        v.say.push("Do two projectors overlap? The blend helper fades one into the other.");
        v.buttons.push({act: "blend", text: "Show the blend helper", tag: SAME});
      }
      v.buttons.push({act: "finish", text: "Finish", tag: aids ? wall : SAME, primary: true},
                     {act: "another", text: "Another projector", tag: aids ? wall : SAME});
    },
  ];
  function view() {
    if (!shows()) {
      const left = isOn("test_card") ? "The test card is still on: the Test card button turns it off." : "";
      return {closed: true, warn: left ? [left] : []};
    }
    if (waiting) return {step: 1, say: ["Adding the Viewport Out…"], warn: [], select: null, buttons: []};
    const n = step(), mine = inst && !adding ? inst : null;
    const wall = mine && (hasScreen(mine) || elsewhere.has(mine.id)) ? NOW : NOT_YET;    // opening counts as on it
    const v = {step: n, say: [], warn: [], select: null, buttons: []};
    STEP[n - 1](v, wall);
    if (mine && n > 1) {
      if (isOn("blackout") || (state.blackout && state.blackout.on)) v.warn.push("Blackout is on: the wall stays black until it is off.");
      const note = own(mine) && own(mine).warning;          // a missing screen, or a picture scaled to fit
      if (note) v.warn.push(note[0].toUpperCase() + note.slice(1));
    }
    if (adding || n > 1) v.buttons.push({act: "back", text: "Back", tag: SAME});
    if (problem) v.warn.push(problem);
    if (busy) for (const b of v.buttons) b.disabled = true;      // greyed, not silently ignored
    return v;
  }

  // ---- presses
  const edit = edits => api("/api/edit", {edits});
  // Fit to a surface on (#973), by hand as the pane's own switch: refused as a corner's drag would be
  const fit = id => edit([{op: "map_fit", id, fit: true, hand: true}]);
  const set = (id, pid, value) => send(CFG.control.param.replace("{instance}", id).replace("{param}", pid), value);
  function go(n) {
    went.set(key(), n);
    if (n === 4) pane.output();             // the corners to drag are the Output view's
  }
  // the parameters a new Mapping starts with: nothing to send over, where it will have a window on
  // a screen (#976), and the module's sender name, numbered, where another Output sends under it:
  // each needs its own
  function starts() {
    const params = state.projector_error ? {} : {send_over: "nothing"};
    const like = mappings()[0], usual = like && param(like, "sender") && param(like, "sender").default;
    if (usual) {
      const names = new Set(state.instances.map(i => param(i, "sender")).filter(Boolean).map(p => p.value));
      let name = usual;
      for (let n = 2; names.has(name); n++) name = `${usual} ${n}`;
      if (name !== usual) params.sender = name;
    }
    return {params};
  }
  // wire the picture picked (or a new Pattern: `pattern`) into the Mapping, adding one where there is
  // none: one edit, so one Undo
  async function wire(pattern) {
    const target = adding || !inst ? null : inst;
    const ids = new Set(state.instances.map(i => i.id).concat((graph().groups || []).map(g => g.id)).map(i => i.toLowerCase()));
    const free = module => { let n = 1; while (ids.has(`${module}${n}`)) n++; return `${module}${n}`; };
    const edits = [];
    let from;
    if (pattern) {
      from = [free("pattern"), "picture"];
      edits.push({op: "add_instance", instance: {module: "pattern", id: from[0]}});
    } else {
      const list = pictures(), now = target && pictureWire();
      const wired = now && list.find(o => o.from[0] === now.from[0] && o.from[1] === now.from[1]);
      from = JSON.parse(choice("picture", list.map(o => o.value), (wired || list[0]).value));
    }
    const id = target ? target.id : free("mapping");
    let port = "picture1";
    if (!target) edits.push({op: "add_instance", instance: {module: "mapping", id, ...starts()}});
    else if (surfaces().length) {
      const now = pictureWire();
      port = now ? now.to[1] : `picture${surfaces()[0].input}`;
    }
    edits.push({op: "add_wire", from, to: [id, port]});
    const r = await edit(edits);
    if (!r.ok) return r;
    used.add(id);
    went.delete(id);
    if (!target) {
      adding = null;
      used.delete("");
      waiting = {id, until: Date.now() + 5000};
      await mappingList.select(id, null, false);      // the window and the node graph show it
    }
    return r;
  }
  const ACTS = {
    guide: () => {
      closed.delete(key());
      used.add(key());
      if (step() === 4) pane.output();
    },
    close: () => {                          // the guide's own: the wall stays as it is
      closed.add(key());
      used.delete(key());
      adding = null;
    },
    use: () => wire(false),
    pattern: () => wire(true),
    unlock: () => api("/api/edit_lock", {locked: false}),
    free: () => edit([{op: "lock", id: inst.id, locked: false}]),
    next: () => {
      const to = step() + 1;
      go(to);
      if (to === 4 && inst && !fitted(inst) && !inst.mapping.locked) return fit(inst.id);    // the Fit step turns it on
    },
    fit: () => fit(inst.id),
    back: () => {
      if (adding) { adding = null; went.set(key(), 5); }
      else go(step() - 1);
    },
    identify: () => api("/api/mapping", {action: "identify"}),
    open: async () => {
      const id = inst.id, [, pick] = screenPick();
      const {name, x, y, width, height} = pick;
      const r = await edit([{op: "map_screen", id, screen: {name, x, y, width, height}}]);
      if (r.ok) { elsewhere.delete(id); went.set(id, 3); }
      return r;
    },
    shut: () => { const id = inst.id; went.set(id, 2); return edit([{op: "map_screen", id, screen: null}]); },
    elsewhere: () => { elsewhere.add(inst.id); went.set(inst.id, 3); },
    card: async () => {
      const id = inst.id;
      went.set(id, step());
      const r = await set(id, "test_card", 1);
      return r.ok ? set(id, "edit", 1) : r;
    },
    finish: async () => {
      const id = inst.id;
      const r = await off(id);
      if (r && !r.ok) return r;
      closed.add(id);
      used.delete(id);
      went.delete(id);
    },
    another: async () => {
      const id = inst.id;
      const r = await off(id);
      if (r && !r.ok) return r;
      // one still to set up (no picture, or no screen where windows open here), else one more
      const spare = mappings().find(m => m.id !== id
        && (!pictureWire(m) || (!state.projector_error && !elsewhere.has(m.id) && !hasScreen(m))));
      if (!spare) { adding = id; return; }
      used.delete(id);
      went.delete(id);
      used.add(spare.id);
      closed.delete(spare.id);
      went.delete(spare.id);
      await mappingList.select(spare.id, null, false);
    },
    blend: () => {
      pane.blend();                         // the pane brings the blend helper into sight
      const list = root.closest("#mapping").querySelector(".blend-list"), title = list.previousElementSibling || list;
      title.scrollIntoView({block: "start"});
      for (const e of [title, list]) {
        e.classList.add("wiz-flash");
        setTimeout(() => e.classList.remove("wiz-flash"), 2500);
      }
    },
  };
  async function off(id) {                  // the test card and outlines
    const r = await set(id, "test_card", 0);
    return r.ok ? set(id, "edit", 0) : r;
  }
  async function press(act) {
    if (busy) return;
    busy = true;
    problem = "";
    if (act !== "close" && act !== "guide") used.add(key());
    render();
    try {
      const r = await ACTS[act]();
      if (r && r.ok === false) problem = r.error || "That can't be done now";
    } catch (err) {
      problem = "That didn't reach the app";
    }
    busy = false;
    render();
  }

  // ---- the strip
  const el = (tag, className, text) => Object.assign(document.createElement(tag), {className: className || "", textContent: text || ""});
  function button({act, text, tag, primary, disabled}) {
    const b = el("button", "wiz-btn" + (primary ? " primary" : "") + (tag === NOW || tag === NUMBERS ? " wall" : "")
                           + (act === "back" ? " wiz-back" : ""));
    b.type = "button";
    b.disabled = !!disabled;
    b.dataset.act = act;
    b.append(el("span", "", text), el("small", "", tag));
    b.onmousedown = e => e.preventDefault();        // the focus stays where it was, so Space stays Take
    b.onclick = () => press(act);
    return b;
  }
  function row(...children) {
    const r = el("div", "wiz-row");
    r.append(...children);
    return r;
  }
  function build(v) {
    const warnings = v.warn.map(w => el("div", "wiz-warn", w));
    if (v.closed)
      return [row(button({act: "guide", text: "Guide", tag: SAME}),
                  el("span", "wiz-about", "Puts this Viewport Out on a projector, step by step.")), ...warnings];
    const steps = el("div", "wiz-steps");
    steps.append(...STEPS.map((name, i) => el("span", "wiz-step" + (i + 1 === v.step ? " now" : ""), `${i + 1} ${name}`)));
    const x = el("button", "wiz-close", "✕");
    x.type = "button";
    x.title = "Close the guide. The wall stays as it is, and the Guide button brings it back";
    x.setAttribute("aria-label", "Close the guide");
    x.onmousedown = e => e.preventDefault();
    x.onclick = () => press("close");
    steps.append(x);
    const card = el("div", "wiz-box");
    card.append(...v.say.map(s => el("div", "wiz-say", s)), ...warnings);
    if (v.select) {
      const list = el("select", "wiz-pick");
      list.setAttribute("aria-label", v.select.label);
      list.append(...v.select.options.map(([value, text]) => new Option(text, value)));
      list.value = v.select.value;
      list.onchange = () => {
        picked.set(`${adding ? "+" : key()}/${v.select.what}`, list.value);
        list.blur();                                // arrows and Space go back to the pane and Take
        render();
      };
      card.append(row(list));
    }
    card.append(row(...v.buttons.map(button)));
    return [steps, card];
  }
  function render() {
    if (!root || !state) return;
    const v = view(), sig = JSON.stringify(v);
    if (sig === drawn) return;                      // a poll that changes nothing redraws nothing
    drawn = sig;
    root.replaceChildren(...build(v));
  }
  function update(s, mapping) {
    state = s;
    inst = mapping;
    if (s.patches_opened !== opened) {          // the ids in it may be the last patch's, for other boxes
      opened = s.patches_opened;
      for (const memory of [went, used, closed, elsewhere, picked]) memory.clear();
      adding = waiting = null;
    }
    if (key() !== at) { at = key(); problem = ""; }
    const ids = new Set(s.instances.map(i => i.id).concat(""));
    for (const memory of [went, used, closed, elsewhere])
      for (const id of [...memory.keys()]) if (!ids.has(id)) memory.delete(id);       // its id goes to the next one added
    if (adding && (!inst || inst.id !== adding)) adding = null;     // another Mapping picked
    if (waiting && (ids.has(waiting.id) || Date.now() > waiting.until)) waiting = null;
    render();
  }
  function element(of) {
    pane = of;
    root = el("div", "map-wizard");
    return root;
  }
  return {element, update};
})();
