// ---------------------------------------------------------------- menu bar
// File | Edit | View | Window | Help, as the host builds it (menu.py: GET /api/menu?window=<id>,
// fetched every second while no menu is open, so its Outputs, patches and panes are current). A pane
// window has View and Window. Alt (or F10) opens it; arrows move, Enter or Space chooses, Esc
// closes. Items marked app_window need the app window (pywebview): a plain browser hides them.
// window.menuReport() is what the self-test reads.
// A searchable menu's type-to-search (#435): every item that does something (fn), at any depth, whose
// label (or its search words: Geometry's "crop") has each word typed, flat, best match first: the
// label itself, then one starting with it, then one with a word starting with it, then the rest of
// the labels that have them, then those found by a search word; shorter, then A-Z, among equals. Each
// keeps its own; shortcut (the dim text on its right) says where it lives ("Shaders › Shadertoy").
// Favourites (#473: favorite, marked by the Shader manager) come first; the ★ Favourites submenu
// (favourites) only repeats them, so it isn't searched: each is found where it lives.
function menuSearch(items, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const q = words.join(" "), found = [];
  (function walk(list, path) {
    for (const it of list || []) {
      if (it.items) { if (it.enabled !== false && !it.favourites) walk(it.items, path.concat(it.label)); }
      else if (it.fn && it.enabled !== false && it.label) {
        const l = it.label.toLowerCase(), also = [l, ...(it.search || [])].join(" ").toLowerCase();
        if (!words.every(w => also.includes(w))) continue;
        const rank = !words.every(w => l.includes(w)) ? 4
                   : l === q ? 0 : l.startsWith(q) ? 1 : l.split(/[^\p{L}\p{N}]+/u).some(w => w.startsWith(words[0])) ? 2 : 3;
        found.push({rank, it: {...it, shortcut: path.join(" › ")}});
      }
    }
  })(items, []);
  found.sort((a, b) => !!b.it.favorite - !!a.it.favorite || a.rank - b.rank || a.it.label.length - b.it.label.length || a.it.label.localeCompare(b.it.label));
  return found.map(f => f.it);
}
const menubar = (() => {
  const inApp = () => !!(window.pywebview && window.pywebview.api);
  const bar = () => $("menubar");
  let model = null, open = [], tops = [];       // open: the menus shown, outermost first: {ul, items, index}
  let search = null;                        // a searchable popup's (#435): {all: its items, query, x, y}
  const MAX_FOUND = 30;
  const load = async () => { model = await api(`/api/menu?window=${encodeURIComponent(WINDOW)}`); keyBindings.set(model.keys); return model; };
  const shown = items => (items || []).filter(i => !i.app_window || inApp());
  const moved = e => e.movementX || e.movementY;      // a real move, not the page changing under a still mouse
  function drawTops() {
    const labels = model.menus.map(m => m.label);
    if (JSON.stringify(labels) === JSON.stringify(tops.map(t => t.textContent))) return;
    bar().textContent = "";
    tops = model.menus.map((m, i) => {
      const b = Object.assign(document.createElement("button"), {className: "top", textContent: m.label});
      b.setAttribute("role", "menuitem"); b.setAttribute("aria-haspopup", "true"); b.tabIndex = -1;
      b.onmousedown = e => { e.preventDefault(); open.length && open[0].top === i ? closeAll() : openTop(i); };
      b.onmousemove = e => { if (moved(e) && open.length && open[0].top !== i) openTop(i); };
      bar().append(b);
      return b;
    });
  }
  function openTop(i) {                     // at once, from the menu as last fetched (kept fresh: start())
    closeMenus();
    tops[i].classList.add("open");
    tops[i].focus();
    const r = tops[i].getBoundingClientRect();
    show(model.menus[i].items, r.left, r.bottom, i);
  }
  function show(items, x, y, top) {
    items = shown(items);
    const ul = document.createElement("ul");
    ul.className = "menu"; ul.setAttribute("role", "menu");
    if (search && !open.length) {           // what was typed, above its items (CSS ::before: they keep their indexes)
      ul.dataset.search = search.query || "Type to search…";
      ul.classList.toggle("typed", !!search.query);
    }
    const level = {ul, items, index: -1, top};
    items.forEach((it, n) => {
      const li = document.createElement("li");
      if (it.separator) { li.setAttribute("role", "separator"); ul.append(li); return; }
      li.setAttribute("role", "menuitem");
      const checked = it.action === "midi_learn" ? midiLearnShown()                   // the page's own settings
        : it.action === "mapping_full" ? mappingPane.full : it.checked;
      if (checked !== undefined) li.setAttribute("aria-checked", String(!!checked));
      if (it.enabled === false) li.setAttribute("aria-disabled", "true");
      if (it.title) li.title = it.title;
      if (it.items) li.classList.add("sub");
      li.innerHTML = `<span class="label"></span><span class="key"></span>`;
      li.firstChild.textContent = it.label; li.lastChild.textContent = it.shortcut || "";
      li.onmousemove = e => { if (moved(e) && level.index !== n) highlight(level, n, true); };
      li.onmousedown = e => { e.preventDefault(); choose(level, n); };
      ul.append(li);
    });
    document.body.append(ul);
    const z = uiZoom(), w = ul.offsetWidth * z, h = ul.offsetHeight * z;     // x, y and innerWidth: the window's px
    ul.style.left = unzoom(Math.max(0, Math.min(x, innerWidth - w))) + "px";
    ul.style.top = unzoom(Math.max(0, Math.min(y, innerHeight - h))) + "px";
    open.push(level);
    return level;
  }
  function highlight(level, n, openSub) {
    const depth = open.indexOf(level);
    while (open.length > depth + 1) open.pop().ul.remove();
    level.index = n;
    [...level.ul.children].forEach((li, k) => li.classList.toggle("active", k === n));
    const it = level.items[n];
    if (openSub && it && it.items && it.enabled !== false) {
      const r = level.ul.children[n].getBoundingClientRect();
      show(it.items, r.right - 2, r.top - 4, level.top);
    }
  }
  function step(level, d) {                 // the next item that isn't a separator
    const n = level.items.length;
    for (let k = 1; k <= n; k++) {
      const i = (level.index + d * k + n * 2) % n;
      if (!level.items[i].separator) return highlight(level, i, false);
    }
  }
  function closeMenus() { while (open.length) open.pop().ul.remove(); tops.forEach(t => t.classList.remove("open")); search = null; }
  function searchFor(query) {               // the searchable popup again, its items those that match, the best one highlighted
    const s = search;
    closeMenus();
    search = {...s, query};
    const all = query ? menuSearch(s.all, query) : s.all, found = all.slice(0, MAX_FOUND);   // one screen's worth
    const more = all.length > found.length ? [{label: `${all.length - found.length} more: type more of the name`, enabled: false}] : [];
    const level = show(found.length || !query ? found.concat(more) : [{label: "No match", enabled: false}], s.x, s.y, null);
    if (query && found.length) highlight(level, 0, false);
  }
  function closeAll() { closeMenus(); if (document.activeElement && bar().contains(document.activeElement)) document.activeElement.blur(); }
  function choose(level, n) {
    const it = level.items[n];
    if (!it || it.separator || it.enabled === false) return;
    if (it.items) return highlight(level, n, true), step(open[open.length - 1], 1);
    closeAll();
    run(it);
  }
  // an item that acts on another pane brings the panes back from the Outputs window filling the window (#964)
  const ELSEWHERE = /^(graph_|delete_selected$|rename_selected$|pane_to_window$|layout_reset$|show_window$)/;
  async function run(it) {
    if (it.confirm && !confirm(it.confirm)) return;
    if (it.fn) return it.fn();              // a popup's own item (popup())
    if (ELSEWHERE.test(it.action) || (it.action === "show_pane" && (it.args.show || it.args.pane === "mapping"))) mappingPane.setFull(false);
    const f = ACTIONS[it.action];
    if (f) await f(it.args || {});
  }
  let altAlone = false;                     // Alt pressed and let go with nothing between: the menu bar
  function onKeyUp(e) {
    if (e.key === "Alt" && altAlone) { e.preventDefault(); open.length ? closeAll() : openTop(0); }
    altAlone = false;
  }
  function onKey(e) {
    const key = e.key;
    altAlone = key === "Alt" && !e.repeat;
    if (!open.length) {
      if (key === "F10") { e.preventDefault(); openTop(0); }
      return;
    }
    const level = open[open.length - 1], top = open[0].top;
    if (search && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.stopPropagation();                  // its keys aren't the page's too (the node graph's B, F, Del, Esc)
      if (key === "Backspace" || (key.length === 1 && (key !== " " || search.query))) {
        e.preventDefault();
        if (key === "Backspace" && !search.query) return;       // nothing typed: keep its place in it
        return searchFor(key === "Backspace" ? search.query.slice(0, -1) : search.query + key);
      }
      if (key === "Tab") { e.preventDefault(); return closeAll(); }   // Tab again closes it, the focus kept where it was
    }
    if (key === "Escape") { e.preventDefault(); open.length > 1 ? open.pop().ul.remove() : closeAll(); }
    else if (key === "ArrowDown") { e.preventDefault(); step(level, 1); }
    else if (key === "ArrowUp") { e.preventDefault(); step(level, -1); }
    else if (key === "ArrowRight") {
      e.preventDefault();
      const it = level.items[level.index];
      if (it && it.items) choose(level, level.index);
      else if (top != null) openTop((top + 1) % tops.length);
    } else if (key === "ArrowLeft") {
      e.preventDefault();
      if (open.length > 1) open.pop().ul.remove();
      else if (top != null) openTop((top - 1 + tops.length) % tops.length);
    } else if (key === "Enter" || key === " ") { e.preventDefault(); choose(level, level.index); }
  }
  // A key's Action (keyBindings) that is this window's menu item: run it as a click would, if it
  // has it, enabled; false if not.
  function runAction(action) {
    const it = findAction(action);
    if (!it || (it.app_window && !inApp()) || it.enabled === false) return false;
    closeAll();
    run(it);
    return true;
  }
  function findAction(action, items) {      // the item an action's shortcut stands for (its confirm, its args)
    for (const it of items || (model ? model.menus.flatMap(m => m.items) : [])) {
      if (it.action === action) return it;
      const sub = it.items && findAction(action, it.items);
      if (sub) return sub;
    }
    return null;
  }
  // ------------------------------------------------ what the items do
  const winApi = () => (inApp() ? window.pywebview.api : null);
  function dialog(title, body, actions) {
    const d = $("dialog");
    $("dialogTitle").textContent = title;
    const b = $("dialogBody"); b.textContent = "";
    if (typeof body === "string") b.append(Object.assign(document.createElement("pre"), {textContent: body})); else b.append(body);
    const a = $("dialogActions"); a.textContent = "";
    for (const [label, fn] of actions || [["Close", null]]) {
      const btn = Object.assign(document.createElement("button"), {textContent: label});
      btn.onclick = () => { d.close(); if (fn) fn(); };
      a.append(btn);
    }
    d.showModal();
  }
  // A dialog's field that takes a path (scoobiekw/MagicLumenSynth#263): the field, for typing or
  // pasting, and beside it Browse…, which opens the system's dialog through the app window's
  // `pick` (window.py: pick_plugin, pick_shader, pick_folder) and puts what was chosen in the
  // field. A browser has no such dialog: Browse… is hidden there and the field stays as it is.
  // Every one is made here, so a test can find them all (test_every_dialog_path_field_has_a_picker).
  function pathField(id, pick, placeholder, value = "") {
    const input = Object.assign(document.createElement("input"), {type: "text", size: 60, id, placeholder, value});
    const api = winApi();
    const browse = Object.assign(document.createElement("button"), {className: "small", textContent: "Browse…",
      title: pick === "pick_folder" ? "Choose a folder" : "Choose a file", hidden: !(api && api[pick])});
    browse.onclick = async () => {
      const chosen = await winApi()[pick]();
      if (chosen) { input.value = chosen; input.dispatchEvent(new Event("input")); }
    };
    const span = document.createElement("span");
    span.append(input, " ", browse);
    return {input, browse, span};
  }
  // The folders added by hand to a list (File > FFGL plugins', File > Scan and Import's), each with
  // Remove, which calls remove(folder).
  function addedFolders(folders, remove) {
    const t = document.createElement("table");
    for (const f of folders || []) {
      const tr = t.insertRow();
      tr.insertCell().textContent = f;
      const off = Object.assign(document.createElement("button"), {className: "small", textContent: "Remove",
        title: "Stop looking in this folder (nothing in it is changed)"});
      off.onclick = () => { $("dialog").close(); remove(f); };
      tr.insertCell().append(off);
    }
    return t;
  }
  // Edit > Canvas size > Custom… (scoobiekw/MagicLumenSynth#353): any width and height, 1 to
  // CFG.max_canvas px a side, as a projection rig's screen needs (5184 × 1080 for three projectors).
  // As a size is typed it says what the size takes in graphics memory, and warns where the patch may
  // not fit the card (GET /api/canvas/cost, host.canvas_cost). The host checks it (host.canvas_size);
  // a size it refuses opens this again with what was typed and why. The canvas is the patch's, so it
  // is kept with the patch as a preset size is.
  function canvasDialog(width, height, error) {
    const box = document.createElement("div");
    box.className = "canvas-custom";
    const sentence = text => text[0].toUpperCase() + text.slice(1) + ".";
    const refused = Object.assign(document.createElement("p"), {className: "bad"});
    if (error) refused.textContent = sentence(error);
    box.append(refused);
    const field = (label, value) => {
      const input = Object.assign(document.createElement("input"),
        {type: "number", min: 1, max: CFG.max_canvas, step: 1, value: value === undefined ? "" : value, required: true});
      const l = document.createElement("label");
      l.append(label + " ", input, " px");
      box.append(l);
      return input;
    };
    const w = field("Width", width), h = field("Height", height);
    box.append(Object.assign(document.createElement("p"), {className: "dim",
      textContent: `1 to ${CFG.max_canvas} px a side: the shape of the screen it fills.`}));
    const says = document.createElement("p"), warns = Object.assign(document.createElement("p"), {className: "warn"});
    box.append(says, warns);
    let asked = 0;
    const cost = async () => {
      const mine = ++asked;
      const r = w.value && h.value
        ? await api(`/api/canvas/cost?${new URLSearchParams({width: w.value, height: h.value})}`) : {ok: true};
      if (mine !== asked) return;       // a later size was typed meanwhile
      says.className = r.ok ? "" : "bad";
      says.textContent = r.ok ? r.says || "" : sentence(r.error);
      warns.textContent = r.warning || "";
    };
    for (const input of [w, h]) input.oninput = () => { refused.textContent = ""; cost(); };
    const set = async () => {
      const r = await api("/api/canvas", {width: w.value, height: h.value});
      if (r && r.ok === false) canvasDialog(w.value, h.value, r.error || "the canvas can't be that size");
    };
    for (const input of [w, h]) input.onkeydown = e => {
      if (e.key === "Enter") { e.preventDefault(); $("dialog").close(); set(); }
    };
    dialog("Canvas size", box, [["Set", set], ["Cancel", null]]);
    w.focus(); w.select();
    if (!error) cost();
  }
  // The Canvas wizard (scoobiekw/MagicLumenSynth#591, canvas_wizard.py), in File and in Edit >
  // Canvas size: three steps for whoever sets up a projection surface. 1, the surface's shape (any
  // ratio). 2, what feeds it: blended projectors (how many across and down, each one's px, the
  // overlap) or one wall controller or processor input. 3, the canvas: what a frame costs this
  // computer now, the largest canvas of that shape File > Settings' frame rate and headroom
  // allow, the surface's own px in the feed, and the one to set, with how each Output scales it and,
  // where the patch may not fit the card's free memory at that size, the canvas dialog's warning.
  // The answers are kept while the page is open, so Back and a second visit start from them.
  const wizardAnswers = {aspect: "", feed: "projectors", across: "3", down: "1", projector: "1920x1080", overlap: "0", input: "3840x2160"};
  function wizardField(label, key, placeholder, width) {
    const i = Object.assign(document.createElement("input"), {type: "text", value: wizardAnswers[key], placeholder});
    if (width) i.style.width = width;
    i.oninput = () => { wizardAnswers[key] = i.value.trim(); };
    const l = document.createElement("label");
    l.append(label + " ", i);
    return l;
  }
  function wizardPara(box, text, cls) {
    return box.appendChild(Object.assign(document.createElement("p"), {textContent: text, className: cls || ""}));
  }
  async function canvasWizard(step = 1, error = "") {
    const box = document.createElement("div");
    box.className = "canvas-fit";
    if (error) wizardPara(box, error[0].toUpperCase() + error.slice(1) + ".", "bad");
    if (step === 1) {
      if (!wizardAnswers.aspect) {
        const r = await api("/api/canvas/wizard");
        wizardAnswers.aspect = r && r.ok ? r.plan.aspect_label : "16:9";
      }
      wizardPara(box, "1 of 3 · The surface: its shape, width to height. A wall 12 m wide and 4 m high is 12:4 (3:1); its size in px is fine too.");
      box.append(wizardField("Shape", "aspect", "16:9", "8em"));
      dialog("Canvas wizard", box, [["Next", () => canvasWizard(2)], ["Cancel", null]]);
      return;
    }
    if (step === 2) {
      wizardPara(box, "2 of 3 · What feeds it.");
      const choice = (value, label) => {
        const r = Object.assign(document.createElement("input"), {type: "radio", name: "wizardFeed", value, checked: wizardAnswers.feed === value});
        r.onchange = () => { wizardAnswers.feed = value; show(); };
        const l = document.createElement("label");
        l.style.display = "block";
        l.append(r, " " + label);
        return l;
      };
      const projectors = document.createElement("p"), controller = document.createElement("p");
      projectors.append(wizardField("Across", "across", "3", "3em"), wizardField("Down", "down", "1", "3em"),
        wizardField("Each", "projector", "1920x1080", "7em"), wizardField("Overlap px", "overlap", "0", "4em"));
      controller.append(wizardField("Its input", "input", "3840x2160", "7em"));
      const show = () => { projectors.hidden = wizardAnswers.feed !== "projectors"; controller.hidden = wizardAnswers.feed !== "controller"; };
      box.append(choice("projectors", "Projectors, side by side or blended (each one driven by a Viewport Out)"), projectors,
        choice("controller", "One wall controller or processor input (Video Out, NDI Out, Full Screen or a Combine feeds it)"), controller,
        choice("", "Neither: only what this computer can draw"));
      show();
      dialog("Canvas wizard", box, [["Back", () => canvasWizard(1)], ["Next", () => canvasWizard(3)], ["Cancel", null]]);
      return;
    }
    const q = new URLSearchParams({aspect: wizardAnswers.aspect, feed: wizardAnswers.feed});
    if (wizardAnswers.feed === "projectors") for (const k of ["across", "down", "projector", "overlap"]) q.set(k, wizardAnswers[k]);
    if (wizardAnswers.feed === "controller") q.set("input", wizardAnswers.input);
    const r = await api("/api/canvas/wizard?" + q);
    if (!r || r.ok === false) { canvasWizard(r && r.field === "aspect" ? 1 : 2, (r && r.error) || "can't work it out now"); return; }
    const plan = r.plan, rec = r.recommend, feed = r.feed;
    const size = s => `${s[0]} × ${s[1]}`;
    const ms = v => `${v.toFixed(1)} ms`;
    const scaleText = f => Math.abs(f - 1) <= 0.02 ? "1:1" : `${f > 1 ? "up" : "down"} ×${f.toFixed(2)}`;
    const scalePair = sc => !sc ? "–" : Math.abs(sc[0] - sc[1]) <= 0.02 ? scaleText(sc[0])
      : `${scaleText(sc[0])} across, ${scaleText(sc[1])} down`;
    wizardPara(box, `3 of 3 · The canvas, for a ${plan.aspect_label} surface.`);
    const rate = r.rate_setting === "auto" ? `${plan.fps} fps (Automatic's fastest)` : `${plan.fps} fps`;
    wizardPara(box, `A frame may take ${ms(plan.budget_ms)}: ${rate} at ${Math.round(plan.headroom * 100)} % headroom (File > Settings).`);
    if (plan.gpu_error) wizardPara(box, plan.gpu_error + ".", "bad");
    if (feed) wizardPara(box, feed.kind === "projectors"
      ? `The projectors light ${size(feed.size)} px; the surface is ${size(feed.native)} of them.`
      : `The input is ${size(feed.size)}; the surface fills ${size(feed.native)} of it${feed.bars ? `, black at the ${feed.bars}` : ""}.`);
    let fallback = null;                    // what Set sets when the GPU can't be timed here
    const warn = () => { if (r.warning) wizardPara(box, r.warning, "warn"); };     // by what says to set a size
    if (!plan.measured && plan.gpu_error) {
      if (plan.cpu_ms !== null) wizardPara(box, `Now, at ${size(plan.canvas)}: the CPU takes ${ms(plan.cpu_ms)} a frame${plan.cpu_ms > plan.budget_ms ? ", over the budget at any canvas" : ""}.`);
      if (feed) {
        fallback = feed.native;
        wizardPara(box, `Without the GPU's time this can only offer the surface's own px, ${size(feed.native)}: set it and watch the status line's fps.`, "best");
        warn();
      }
    } else if (!plan.measured) {
      wizardPara(box, "Measuring what a frame costs… keep the show's heaviest look on air; this works it out again in a moment.", "dim");
      setTimeout(() => { if ($("dialog").open && $("dialog").contains(box)) { $("dialog").close(); canvasWizard(3); } }, 1500);
    } else {
      wizardPara(box, `Now, at ${size(plan.canvas)}: the GPU takes ${ms(plan.gpu_ms)} a frame, the CPU ${ms(plan.cpu_ms)}.`);
      if (plan.largest) wizardPara(box, `The largest ${plan.aspect_label} canvas that keeps ${plan.fps} fps: ${size(plan.largest)}.`);
      const say = {
        native: () => `Set ${size(rec.size)}: the surface's own px, which this computer draws at ${plan.fps} fps.`,
        frame_rate: () => `Set ${size(rec.size)}` + (feed ? `, and the outputs scale it ${scaleText(rec.scale)} to the surface's ${size(feed.native)}: smooth first, sharp second.` : "."),
        cpu: () => (plan.cpu_rate ? `The CPU's share is over the budget at any canvas: this patch keeps ${plan.cpu_rate} fps whatever the canvas. Set that rate in File > Settings (then run this again), or lighten the patch.`
          : "The CPU's share is over the budget at every rate offered: lighten the patch.") + (rec.size ? ` Meanwhile ${size(rec.size)} is the surface's own px.` : ""),
        gpu: () => `No ${plan.aspect_label} canvas keeps ${plan.fps} fps on this GPU: lower the frame rate in File > Settings.`,
      }[rec.why];
      if (say) wizardPara(box, say(), rec.why === "cpu" || rec.why === "gpu" ? "bad" : "best");
      warn();
      if (rec.check) wizardPara(box, `${size(rec.size)} is smaller than any canvas measured, so its GPU time is a guess: set it and run the wizard again to check.`);
      const t = document.createElement("table");
      t.innerHTML = "<tr><th>Canvas</th><th>GPU, predicted</th><th></th></tr>";
      for (const x of plan.rows) {
        const tr = t.insertRow();
        const marks = [x.fits ? "fits" : "over", x.guess ? "a guess" : "", x.current ? "now" : "",
          plan.largest && x.size[0] === plan.largest[0] && x.size[1] === plan.largest[1] ? "largest" : ""].filter(Boolean);
        tr.className = marks.includes("largest") ? "best" : x.fits ? "" : "over";
        tr.insertCell().textContent = size(x.size);
        tr.insertCell().textContent = ms(x.gpu_ms);
        tr.insertCell().textContent = marks.join(", ");
      }
      box.append(t);
      wizardPara(box, plan.measured_at.length > 1
        ? `GPU time predicted from ${plan.measured_at.map(size).join(", ")}: ${ms(plan.fixed_ms)} a frame and ${ms(plan.per_mpx_ms)} per million pixels.`
        : "GPU time predicted from this canvas alone, in proportion to the pixels: high for a larger canvas, on the safe side, and a guess for a smaller one. Set a canvas and run the wizard again to measure at two and sharpen it.", "dim");
    }
    if (r.outputs.length) {
      const t = document.createElement("table");
      t.innerHTML = `<tr><th>Output</th><th>Sends</th><th>From the canvas now</th>${rec.size ? `<th>At ${size(rec.size)}</th>` : ""}</tr>`;
      for (const o of r.outputs) {
        const tr = t.insertRow();
        const other = o.kind === "combine" ? "its Viewport Outs' own" : "the canvas as it is";
        tr.insertCell().textContent = o.name || o.id;
        tr.insertCell().textContent = size(o.size);
        tr.insertCell().textContent = o.kind === "mapping" ? scalePair(o.scale) : other;
        if (rec.size) tr.insertCell().textContent = o.kind === "mapping" ? scalePair(o.scale_set) : o.kind === "combine" ? other : size(rec.size);
      }
      box.append(t);
    } else {
      wizardPara(box, "No Outputs in this patch yet.", "dim");
    }
    wizardPara(box, "Viewport Outs scale for you, each to its projector; a wall controller scales what Video Out, NDI Out or Full Screen send.", "dim");
    const target = rec.size || fallback;
    const set = async () => {
      const done = await api("/api/canvas", {width: target[0], height: target[1]});
      if (done && done.ok === false) canvasDialog(target[0], target[1], done.error);
    };
    const settable = target && (target[0] !== plan.canvas[0] || target[1] !== plan.canvas[1]);
    dialog("Canvas wizard", box, [["Back", () => canvasWizard(2)], ...(settable ? [[`Set ${size(target)}`, set]] : []), ["Close", null]]);
  }
  // File > FFGL plugins (ffgl_sources.py): what the scan made of each plugin file, a rescan, a
  // plugin file anywhere (its path: copied into the plugins folder), and another try for one that failed or stopped
  // the host as it loaded.
  async function pluginsDialog(r) {
    r = r || await api("/api/ffgl", {action: "list"});
    const box = document.createElement("div");
    if (r.error) box.append(Object.assign(document.createElement("p"), {className: "error", textContent: r.error}));
    if (r.folders) box.append(Object.assign(document.createElement("p"), {textContent:
      "Plugins are found in " + r.folders.join("; ") + " (subfolders are submenus); File > Scan and Import brings them in from Resolume's folders."}));
    const t = document.createElement("table");
    for (const f of r.found || []) {
      const tr = t.insertRow();
      tr.insertCell().textContent = f.name;
      tr.insertCell().textContent = f.module ? "in the add menu (Shaders > FFGL)" : (f.bad ? "skipped: " : "can't load: ") + f.error;
      tr.title = f.path;
      const c = tr.insertCell();
      if (!f.module) {
        const again = Object.assign(document.createElement("button"), {className: "small", textContent: "Try again"});
        again.onclick = async () => { $("dialog").close(); pluginsDialog(await api("/api/ffgl", {action: "retry", path: f.path})); };
        c.append(again);
      }
    }
    if (!(r.found || []).length) box.append(Object.assign(document.createElement("p"), {textContent: "No plugins found."}));
    box.append(t);
    const path = pathField("ffglPath", "pick_plugin", "A plugin file's path (C:\\...\\Plugin.dll)").input;
    const add = document.createElement("p"); add.append("Copy in a plugin from anywhere: ", path.parentNode);
    // a folder of plugins scanned where it is (kept in settings, removable: scoobiekw/MagicLumenSynth#263)
    const folder = pathField("ffglFolder", "pick_folder", "A folder of plugins (C:\\...\\Plugins)");
    const addFolder = Object.assign(document.createElement("button"), {className: "small", textContent: "Add folder",
      title: "Scan this folder for plugins too, where it is (nothing is copied)"});
    addFolder.onclick = async () => { $("dialog").close(); pluginsDialog(await api("/api/ffgl", {action: "add_folder", path: folder.input.value})); };
    const scan = document.createElement("p"); scan.append("Or scan a folder of plugins too: ", folder.span, " ", addFolder);
    box.append(add, scan);
    if ((r.added || []).length) box.append(addedFolders(r.added, async f =>
      pluginsDialog(await api("/api/ffgl", {action: "remove_folder", path: f}))));
    box.append(Object.assign(document.createElement("p"), {textContent:
      "The host doesn't check a plugin's license: using it within its license is up to you."}));
    dialog("FFGL plugins", box, [
      ["Add", async () => pluginsDialog(await api("/api/ffgl", {action: "pick", path: path.value}))],
      ["Rescan", async () => pluginsDialog(await api("/api/ffgl", {action: "rescan"}))], ["Close", null]]);
  }
  // File > Scan and Import (shader_folders.py): the usual other places that hold shaders or plugins
  // (the standard ISF folders, Resolume's Extra Effects, Downloads and the zips in it), each with what it has and how
  // much of it isn't in yet; those ticked are copied into the Shaders folder.
  async function importDialog(r) {
    if (!r) {
      dialog("Scan and Import", "Looking in the usual places…");
      r = await api("/api/import_shaders", {});
      $("dialog").close();
    }
    const box = document.createElement("div");
    if (r.error) box.append(Object.assign(document.createElement("p"), {className: "error", textContent: r.error}));
    if (r.copied !== undefined) box.append(Object.assign(document.createElement("p"), {textContent:
      `Copied ${r.copied} file${r.copied === 1 ? "" : "s"} in: they are in the node graph's add menu, under Shaders.`}));
    if (r.skipped) box.append(Object.assign(document.createElement("p"), {className: "error", textContent: r.skipped}));
    if (r.warning) box.append(Object.assign(document.createElement("p"), {className: "error", textContent: r.warning}));
    // #479: what this import brought in, to cull in the Shader manager (its Last import filter)
    const imported = (r.imported || []).length;
    const review = imported && !r.warning ? [["Review in Shader manager", () => {
      shaderManagerPanel.review();
      api("/api/layout", {op: "show", pane: "shaders"}).then(done);
    }]] : [];
    const places = r.places || [];
    if (!places.length) box.append(Object.assign(document.createElement("p"), {textContent:
      "No shaders or plugins found in the usual places (the ISF folders, Resolume's Extra Effects, Downloads)" +
      ((r.added || []).length ? " or the folders added below." : ".")}));
    const t = document.createElement("table"), ticks = [];
    for (const pl of places) {
      const tr = t.insertRow();
      const tick = Object.assign(document.createElement("input"), {type: "checkbox", checked: pl.new > 0});
      tick.dataset.place = pl.id; ticks.push(tick);
      tr.insertCell().append(tick);
      tr.insertCell().textContent = `${pl.kind} from ${pl.name}`;
      tr.insertCell().textContent = `${pl.files.length} found, ${pl.new ? pl.new + " new" : "all in already"}`;
      tr.title = `${pl.folder}\ninto ${pl.into}\n\n${pl.files.slice(0, 30).join("\n")}${pl.files.length > 30 ? "\n…" : ""}`;
    }
    box.append(t, Object.assign(document.createElement("p"), {textContent:
      "Ticked places are copied into the Shaders folder, each into a folder named after where it came from; " +
      "nothing is moved or changed where it is. The host doesn't check a shader's or plugin's license."}));
    // another folder to look in (an ISF folder, say), kept in settings, removable (scoobiekw/MagicLumenSynth#263)
    const folder = pathField("importFolder", "pick_folder", "Another folder to look in (C:\\...\\Shaders)");
    const look = Object.assign(document.createElement("button"), {className: "small", textContent: "Look here too",
      title: "Look in this folder too, now and each time (nothing in it is changed)"});
    const again = async body => {
      dialog("Scan and Import", "Looking…");
      const done = await api("/api/import_shaders", body);
      $("dialog").close();
      importDialog(done);
    };
    look.onclick = () => { $("dialog").close(); again({add_folder: folder.input.value}); };
    const more = document.createElement("p"); more.append("Look in another folder too: ", folder.span, " ", look);
    box.append(more);
    if ((r.added || []).length) box.append(addedFolders(r.added, f => again({remove_folder: f})));
    dialog("Scan and Import", box, [...review, ...(places.length ? [
      ["Import", async () => {
        const picked = ticks.filter(c => c.checked).map(c => c.dataset.place);
        dialog("Scan and Import", "Copying them in…");
        const done = await api("/api/import_shaders", {places: picked});
        $("dialog").close();
        importDialog(done);
      }]] : []), ["Close", null]]);
  }
  // File > Add shader (shader_sources.py): an ISF .fs, a Shadertoy .json export or a MilkDrop .milk
  // preset, picked with its other files or given by its path (which brings the files it links to
  // along). It is kept in the Shaders folder and offered as a module (the node graph's add
  // menu); its text is never changed. An error opens it again with the path typed (`kept`: {path}).
  const LICENCE = "The host doesn't check a shader's license: using it within its license is up to you. Its credit shows on the module.";
  const shaderAdded = r => dialog("Add shader", `Added: ${r.name || r.module}. It is in the node graph's add menu.`
    + ((r.missing || []).length ? ` These images it reads weren't found, so they read black: ${r.missing.join(", ")}.` : ""));
  function shaderDialog(error, kept = {}) {
    const box = document.createElement("div");
    const file = Object.assign(document.createElement("input"), {type: "file", multiple: true,
      accept: ".fs,.vs,.json,.milk,.milk2,.png,.jpg,.jpeg,.gif,.bmp,.tif,.tiff,.tga,.dds", id: "shaderFile"});
    const from = document.createElement("p");
    from.append("A file (an ISF .fs, with its .vs and IMPORTED images if it has them; a Shadertoy JSON export; "
      + "or a MilkDrop .milk preset, with the images its shaders read): ", file);
    const {input: path, span: pathSpan} = pathField("shaderPath", "pick_shader", "C:\\...\\Preset.milk", kept.path || "");
    const fromPath = document.createElement("p");
    fromPath.append("Or its path on this computer, which brings the files it links to along: ", pathSpan);
    const bad = Object.assign(document.createElement("p"), {className: "bad", textContent: error || ""});
    box.append(from, fromPath, Object.assign(document.createElement("p"), {textContent:
      "To paste Shadertoy code instead: File > Paste Shadertoy shader. " + LICENCE}), bad);
    const add = async () => {
      let r;
      const picked = [...file.files];
      const main = picked.find(f => /\.(fs|json|milk2?)$/i.test(f.name));
      if (picked.length && !main) {
        r = {ok: false, error: "pick the shader itself (.fs, .json or .milk) with its other files"};
      } else if (main) {
        const base64 = async f => {
          const bytes = new Uint8Array(await f.arrayBuffer());
          let text = "";
          for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
          return btoa(text);
        };
        const files = await Promise.all(picked.filter(f => f !== main).map(async f => ({name: f.name, data: await base64(f)})));
        r = await api("/api/shader", {filename: main.name, text: await main.text(), files});
      } else if (path.value.trim()) {
        r = await api("/api/shader", {path: path.value.trim()});
      } else {
        r = {ok: false, error: "pick a shader file, or give its path"};
      }
      if (r.ok) return shaderAdded(r);
      shaderDialog(r.error, {path: path.value});
    };
    dialog("Add shader", box, [["Add", add], ["Cancel", null]]);
  }
  // File > Paste Shadertoy shader (shader_sources.pasted): Shadertoy code pasted tab by tab, kept and
  // offered as Add shader keeps a file, under the name typed (the add menu's, the box's and this
  // dialog's). Add compiles it first (POST /api/shader, App._add_pasted): while it doesn't compile
  // the dialog stays open with the code, each error on a line of its own at the pasted tab's line,
  // and nothing is kept. Add and place also puts a box of it in the node graph: onto the selected
  // wire, else at the middle of the view. Edit code (a pasted shader's box) opens it again with the
  // box's code (`kept`: {name, tabs, edit: its module id}); Save replaces the shader, and its boxes run it.
  function pasteShaderDialog(kept = {}) {
    const box = document.createElement("div");
    const name = Object.assign(document.createElement("input"), {type: "text", placeholder: "Name", id: "shaderName",
      value: kept.name || "", readOnly: !!kept.edit, title: kept.edit ? "Edit code keeps its name" : ""});
    const tabs = {};
    box.append(Object.assign(document.createElement("p"), {textContent:
      "Paste Shadertoy code, tab by tab (Image is needed; leave the tabs it doesn't have empty):"}), name);
    for (const t of ["Image", "Buffer A", "Buffer B", "Buffer C", "Buffer D", "Common"]) {
      const code = (kept.tabs || {})[t] || "";
      tabs[t] = Object.assign(document.createElement("textarea"), {rows: t === "Image" || code ? 6 : 2, cols: 70,
        placeholder: t, spellcheck: false, value: code});
      tabs[t].dataset.tab = t;
      box.append(Object.assign(document.createElement("div"), {textContent: t}), tabs[t]);
    }
    const bad = Object.assign(document.createElement("div"), {className: "bad paste-errors", id: "pasteErrors"});
    box.append(Object.assign(document.createElement("p"), {textContent: LICENCE}), bad);
    const showErrors = r => {               // each error on a line of its own, at the pasted tab's line
      bad.textContent = "";
      const errors = r.errors && r.errors.length ? r.errors : [{text: r.error || "it couldn't be kept"}];
      if (r.errors && r.errors.length) bad.append(Object.assign(document.createElement("p"),
        {textContent: `${name.value.trim() || "pasted"} doesn't compile:`}));
      for (const e of errors) bad.append(Object.assign(document.createElement("div"), {className: "paste-error",
        textContent: (e.tab ? e.tab + (e.line ? ` line ${e.line}` : "") + ": " : "") + e.text}));
    };
    const add = async place => {
      const buttons = [...$("dialogActions").children];
      buttons.forEach(b => { b.disabled = true; });
      bad.textContent = "Compiling…";
      let r;
      try {
        r = await api("/api/shader", {name: name.value, tabs: Object.fromEntries(
          Object.entries(tabs).map(([k, el]) => [k, el.value])), ...(kept.edit ? {edit: kept.edit} : {})});
      } catch (err) {
        r = {ok: false, error: `the app didn't answer (${err.message || err})`};
      } finally {
        buttons.forEach(b => { b.disabled = false; });
      }
      if (!r.ok) return showErrors(r);
      $("dialog").close();
      if (r.warning) return dialog(kept.edit ? "Edit code" : "Paste Shadertoy shader", r.warning);
      if (place) {
        const placed = window.graphPlaceModule ? await window.graphPlaceModule(r.module)
          : await api("/api/edit", {edits: [{op: "add_instance", instance: {module: r.module}}]});
        if (!placed.ok) return dialog("Paste Shadertoy shader", `Added ${r.name}, but couldn't place it: ${placed.error || "that edit can't apply"}`);
        return;
      }
      if (!kept.edit) shaderAdded(r);
    };
    const actions = kept.edit ? [["Save", () => add(false)], ["Cancel", null]]
      : [["Add", () => add(false)], ["Add and place", () => add(true)], ["Cancel", null]];
    dialog(kept.edit ? `Edit code: ${kept.name}` : "Paste Shadertoy shader", box, actions);
    [...$("dialogActions").children].forEach((b, i) => {      // Add stays in the dialog until it compiles
      if (actions[i][1]) b.onclick = actions[i][1];
    });
  }
  // Edit code… on a pasted shader's box (its card's button, or the node graph's box menu)
  async function editShaderCode(iid) {
    const r = await api("/api/shader", {code: iid});
    if (!r.ok) return dialog("Edit code", r.error || "That box's code can't be read");
    pasteShaderDialog({name: r.name, tabs: r.tabs, edit: r.module});
  }
  // File > Settings: the ports (settings.read_ports), kept for the next start. A port the command
  // line gave this run says so: it wins over the one kept here while it is given. Then the frame
  // rate and its headroom (settings.read_frame_rate), and the GPU memory the modules' histories
  // may take (settings.read_history), the Quality (settings.read_quality) and the beats the Blackout
  // fades over (settings.read_blackout), which take effect at once. Last, the Shaders folder
  // (Host.shaders_folder, scoobiekw/MagicLumenSynth#266): a new one asks whether to move what the
  // old one holds there (shaderFolderDialog); and the exported TouchOSC layout's colours
  // (settings.read_touchosc) and serving the layout to TouchOSC (touchosc_serve.py, #583: on at
  // once when saved). Each section is in one of the tabs (settingsTabs,
  // #494): buttons, so Tab reaches them and Enter or Space opens one. `at`, a section's name,
  // opens its tab; else the tab opened last in this browser (localStorage), else the first.
  async function settingsDialog(at) {
    const st = await api("/api/settings");
    const tabs = settingsTabs(), panels = {}, buttons = {}, KEPT = "lumensynth.settings.tab";
    const bar = Object.assign(document.createElement("div"), {className: "settings-tabs"});
    const box = document.createElement("div");
    box.append(bar);
    const openTab = name => {
      localStorage.setItem(KEPT, name);
      for (const t of tabs) {
        buttons[t.name].classList.toggle("active", t.name === name);
        buttons[t.name].setAttribute("aria-current", String(t.name === name));
        panels[t.name].hidden = t.name !== name;
      }
    };
    for (const t of tabs) {
      buttons[t.name] = Object.assign(document.createElement("button"), {className: "settings-tab", textContent: t.name,
        title: t.sections.join(", ")});
      buttons[t.name].onclick = () => openTab(t.name);
      panels[t.name] = Object.assign(document.createElement("div"), {className: "settings-panel"});
      panels[t.name].dataset.tab = t.name;
      bar.append(buttons[t.name]);
      box.append(panels[t.name]);
    }
    const section = (title, ...nodes) => {         // in the tab that lists it; one none lists is a mistake
      const tab = tabs.find(t => t.sections.includes(title));
      if (!tab) throw new Error(`settingsTabs() has no tab for "${title}"`);
      panels[tab.name].append(Object.assign(document.createElement("h3"), {textContent: title}), ...nodes);
    };
    const labels = {http: "Page (HTTP)", osc: "OSC in", feedback: "OSC feedback out", rtpmidi: "rtpMIDI",
                    oscquery: "OSCQuery (TCP)", controller: "Web controller (TCP)"};
    const notes = {http: "the next free of 20 if it's taken", rtpmidi: "and the port after it",
                   oscquery: "the parameter tree for Chataigne and other OSCQuery clients",
                   controller: "the tablet page, while File > Settings > Web controller is on"};
    const t = document.createElement("table"), inputs = {};
    for (const key of Object.keys(labels)) {
      const tr = t.insertRow();
      tr.insertCell().textContent = labels[key];
      inputs[key] = Object.assign(document.createElement("input"), {type: "number", min: 1024, max: 65535,
        value: st.ports[key], id: `port_${key}`});
      tr.insertCell().append(inputs[key]);
      const now = st.running[key];
      const said = tr.insertCell();
      said.textContent = [notes[key], st.from_flags.includes(key) ? `${now} now, from the command line`
        : now !== st.ports[key] ? `${now} now` : ""].filter(Boolean).join("; ");
      // a port another program has on this computer (st.not_serving, tcp_port.py): not served, and why
      if (st.not_serving[key]) said.append(Object.assign(document.createElement("p"), {className: "bad",
        id: `port_${key}_error`, textContent: `${st.not_serving[key]}. Give it another port here.`}));
    }
    const error = Object.assign(document.createElement("p"), {className: "bad", id: "settingsError"});
    section("Ports", t, Object.assign(document.createElement("p"), {textContent:
      "Changed ports take effect the next time MagicLumenSynth starts (an update's restart included). "
      + `Default: ${Object.keys(labels).map(k => `${labels[k]} ${st.defaults[k]}`).join(", ")}.`}));
    const fed = (STATE && STATE.osc && STATE.osc.feedback && STATE.osc.feedback.targets) || [];
    section("OSC feedback goes to", Object.assign(document.createElement("p"), {id: "feedbackTargets", textContent: fed.length
                 ? fed.join(", ") + ": every controller that sent OSC lately (TouchOSC, Chataigne...), and the feedback host if set"
                 : "No controller yet: each one that sends OSC gets feedback from then on (several at once)"}));
    const oldNames = Object.assign(document.createElement("input"), {type: "checkbox", id: "oldOscNames", checked: st.osc_names.use_0_3});
    const onl = document.createElement("label");
    onl.append(oldNames, " Use 0.3 and earlier OSC addresses");
    section("OSC addresses", onl, Object.assign(document.createElement("p"), {textContent:
      "0.4 spells its addresses the American way: center_x, color_mode and saved_color were centre_x, colour_mode and saved_colour. "
      + "Tick this if a controller was set up for 0.3 or earlier: OSC feedback, OSCQuery and the TouchOSC layouts served and exported "
      + "then use the old addresses. Messages to either are always taken. The labels here stay as in 0.4. "
      + `Default: ${st.osc_names_default.use_0_3 ? "on" : "off"}.`}));
    section("Clock sources", clockSources(),
               Object.assign(document.createElement("p"), {textContent:
                 "The first one there leads the master clock; Tap tempo always comes last. A change applies at once and is kept in the patch."}));
    // Tap, ÷2, ×2 and Resync to Pulse's OSC input (#532, pulse_out.py): they guide its beat
    // detection; on or off, where Pulse listens and the address of each (Pulse's own, as they come).
    const pk = st.pulse, pd = st.pulse_default;
    let tr;
    const pulseOn = Object.assign(document.createElement("input"), {type: "checkbox", id: "pulseOn", checked: pk.on});
    const pulseHost = Object.assign(document.createElement("input"), {type: "text", value: pk.host, id: "pulseHost"});
    const pulsePort = Object.assign(document.createElement("input"), {type: "number", min: 1, max: 65535,
      value: pk.port, id: "pulsePort"});
    const pulseAddresses = {};
    const pulseTable = Object.assign(document.createElement("table"), {id: "pulseOut"});
    tr = pulseTable.insertRow();
    tr.insertCell().textContent = "Send";
    tr.insertCell().append(pulseOn);
    tr.insertCell().textContent = "Tap, ÷2, ×2 and Resync to Pulse too (Pulse: Preferences > OSC, OSC Input on), and not to Link's other apps: Pulse moves Link's tempo";
    tr = pulseTable.insertRow();
    tr.insertCell().textContent = "Host";
    tr.insertCell().append(pulseHost);
    tr.insertCell().textContent = "the computer Pulse runs on";
    tr = pulseTable.insertRow();
    tr.insertCell().textContent = "Port";
    tr.insertCell().append(pulsePort);
    tr.insertCell().textContent = "Pulse's Input Port";
    for (const [key, name] of [["tap", "Tap"], ["half", "÷2"], ["double", "×2"], ["resync", "Resync"]]) {
      pulseAddresses[key] = Object.assign(document.createElement("input"), {type: "text", value: pk.addresses[key],
        id: `pulse_${key}`});
      tr = pulseTable.insertRow();
      tr.insertCell().textContent = name;
      tr.insertCell().append(pulseAddresses[key]);
      tr.insertCell().textContent = "Pulse's OSC Input Mapping";
    }
    const ps = st.pulse_status;
    section("Pulse", pulseTable, Object.assign(document.createElement("p"), {id: "pulseNow",
      textContent: ps && ps.error ? ps.error : ps && ps.looking_up ? `Looking for ${pk.host}…`
        : ps && ps.sent ? `${ps.sent} sent since it started.` : ""}),
      Object.assign(document.createElement("p"), {textContent:
        "Pulse leads the clock from the music; these guide its beat detection rather than replace it. "
        + "While on, tap, ÷2 and ×2 reach Link only through Pulse: turn it off when Pulse isn't running. "
        + `Default: off, ${pd.host}:${pd.port}, ${Object.values(pd.addresses).join(" ")}.`}));
    const ft = document.createElement("table");
    const rate = Object.assign(document.createElement("select"), {id: "frameRate"});
    for (const r of st.rates.concat([st.auto]))
      rate.append(new Option(r === st.auto ? "Automatic" : `${r} fps`, String(r)));
    rate.value = String(st.frame_rate.rate);
    const [lo, hi] = st.headroom_range.map(h => Math.round(h * 100));
    const headroom = Object.assign(document.createElement("input"), {type: "number", min: lo, max: hi, step: 1,
      value: Math.round(st.frame_rate.headroom * 100), id: "headroom"});
    const viewerFps = Object.assign(document.createElement("input"), {type: "number", min: st.viewer_rate_range[0],
      max: st.viewer_rate_range[1], step: 1, value: st.frame_rate.viewers, id: "viewerFps"});
    tr = ft.insertRow();
    tr.insertCell().textContent = "Frame rate";
    tr.insertCell().append(rate);
    const rateSays = tr.insertCell();             // what the chosen rate does, as it's chosen
    const sayRate = () => rateSays.textContent = st.fps_pinned ? `${st.fps_pinned} fps now, given this run`
      : rate.value === st.auto ? `Automatic: the fastest of ${st.rates.join(", ")} fps that renders within the headroom; it only goes down while a Full Screen or a projector shows the picture`
      : `${rate.value} fps while a frame renders in time; past that the fps drops`;
    rate.onchange = sayRate;
    sayRate();
    tr = ft.insertRow();
    tr.insertCell().textContent = "Headroom";
    tr.insertCell().append(headroom, " %");
    tr.insertCell().textContent = "of a frame the render may take; over it the status line's fps turns amber";
    tr = ft.insertRow();
    tr.insertCell().textContent = "Viewers";
    tr.insertCell().append(viewerFps, " fps");
    tr.insertCell().textContent = "at most, for every Viewer pane (each Viewer's own Refresh cap too): lower leaves the GPU more for the show";
    section("Frame rate", ft, Object.assign(document.createElement("p"), {textContent:
      `The frame rate changes at once. Default: ${st.frame_rate_defaults.rate} fps, ${Math.round(st.frame_rate_defaults.headroom * 100)} % headroom, Viewers ${st.frame_rate_defaults.viewers} fps.`}));
    const quality = Object.assign(document.createElement("select"), {id: "quality"});
    for (const q of st.quality_levels) quality.append(new Option(q.name, q.id));
    quality.value = st.quality.level;
    const says = document.createElement("td");
    const sayQuality = () => says.textContent = st.quality_levels.find(q => q.id === quality.value).says;
    quality.onchange = sayQuality;
    const qt = document.createElement("table");
    tr = qt.insertRow();
    tr.insertCell().textContent = "Quality";
    tr.insertCell().append(quality);
    tr.append(says);
    sayQuality();
    section("Quality", qt, Object.assign(document.createElement("p"), {textContent:
      "Lower is faster. Changing how the wires are kept loads the patch again as it is: its feedback and delays start empty. "
      + `Default: ${st.quality_levels.find(q => q.id === st.quality_default.level).name}.`}));
    const thumbsOnAir = Object.assign(document.createElement("input"), {type: "checkbox", id: "thumbsOnAir",
      checked: st.thumbnails.on_air});
    const thl = document.createElement("label");
    thl.append(thumbsOnAir, " Update the modules' thumbnails while an Output is on air");
    section("Thumbnails", thl, Object.assign(document.createElement("p"), {textContent:
      "Off, each thumbnail keeps its last picture while an Output is on air, and catches up once none is "
      + "(a module that has none yet still gets one): "
      + "working them out and reading them back costs every few frames time a large patch needs. Viewers stay live. "
      + `Default: ${st.thumbnails_default.on_air ? "on" : "off"}.`}));
    const spareFrame = Object.assign(document.createElement("input"), {type: "checkbox", id: "spareFrame",
      checked: st.full_screen.spare});
    const sfl = document.createElement("label");
    sfl.append(spareFrame, " Keep one frame ready, so that none is skipped");
    section("Full Screen", sfl, Object.assign(document.createElement("p"), {textContent:
      "On, movement is smoother and the picture can reach the display up to one frame later (33 ms at 30 fps). "
      + "Off, a busy moment can skip a frame. "
      + `It works where the display's refresh is a multiple of the frame rate, as 60 Hz is of 30 fps. Default: ${st.full_screen_default.spare ? "on" : "off"}.`}));
    const [bklo, bkhi] = st.blackout_range;
    const blackoutBeats = Object.assign(document.createElement("input"), {type: "number", min: bklo, max: bkhi, step: 1,
      value: st.blackout.beats, id: "blackoutBeats"});
    const bt = document.createElement("table");
    tr = bt.insertRow();
    tr.insertCell().textContent = "Fade";
    tr.insertCell().append(blackoutBeats, " beats");
    tr.insertCell().textContent = "of the master clock every Output takes to fade to black, and back (0: a cut)";
    section("Blackout", bt, Object.assign(document.createElement("p"), {textContent:
      `Ctrl+Shift+B, its OSC address (Help > OSC addresses) or the TouchOSC layout's Blackout button. Previews and Viewers stay live. Default: ${st.blackout_default.beats} beats.`}));
    const keysButton = Object.assign(document.createElement("button"), {textContent: "Change keys…", id: "settingsKeys"});
    keysButton.onclick = () => keysPage();
    section("Keys", keysButton,
               Object.assign(document.createElement("p"), {textContent:
                 "Every Action's keys, under its Scope. A change applies at once in every window and is kept in the settings, not the patch."}));
    const [blo, bhi] = st.history_range;
    const budget = Object.assign(document.createElement("input"), {type: "number", min: blo, max: bhi, step: 0.25,
      value: st.history.budget_gb, id: "historyBudget"});
    const ht = document.createElement("table");
    tr = ht.insertRow();
    tr.insertCell().textContent = "Budget";
    tr.insertCell().append(budget, " GB");
    tr.insertCell().textContent = "of GPU memory the modules' past frames may take between them";
    section("History memory", ht, Object.assign(document.createElement("p"), {textContent:
      `A module whose history would go over it passes its input through until it fits. Default: ${st.history_defaults.budget_gb} GB.`}));
    const sf = st.shaders_folder;
    const shaders = sf ? pathField("shadersFolder", "pick_folder", sf.default, sf.path) : null;
    if (sf) {
      section("Shaders folder", shaders.span,
        Object.assign(document.createElement("p"), {textContent:
          "Where shaders and plugins are kept, a folder per kind in it (ISF, Shadertoy, FFGL, MilkDrop): File > Scan and Import "
          + `and File > Add shader copy into it. Changing it offers to move what is in the old one. Default: ${sf.default}.`}));
    }
    // The exported TouchOSC layout's colours (#568, touchosc_palette.py): a picker per tab colour,
    // the rig's where none is kept. Saved as they stand; the host keeps only those not the rig's.
    const rigPalette = st.touchosc_rig, kept = st.touchosc.palette, swatches = {};
    const PALETTE_ROWS = [["layers", "Perform tabs", "in turn along Perform's tab row (A1, A2, A FX...): each tab's level and page take its color"],
                          ["master", "Master level", "the tab(s) over the Master level"],
                          ["slots", "Master row and Setup", "in turn: the master row's slot tabs (Cam 1...), and Setup's tabs"],
                          ["perform", "Perform tab", "on the master row"], ["setup", "Setup tab", "on the master row"]];
    const pt = Object.assign(document.createElement("table"), {id: "toscPalette"});
    for (const [key, name, says] of PALETTE_ROWS) {
      const rigs = [].concat(rigPalette[key]), mine = [].concat(kept[key] || []);    // null in a kept list: the rig's
      const values = rigs.map((c, k) => mine[k] || c);
      swatches[key] = values.map((v, k) => Object.assign(document.createElement("input"), {type: "color", value: v, className: "swatch",
        id: `tosc_${key}${Array.isArray(rigPalette[key]) ? k + 1 : ""}`, title: `${name}${values.length > 1 ? ` ${k + 1}` : ""}`}));
      tr = pt.insertRow();
      tr.insertCell().textContent = name;
      tr.insertCell().append(...swatches[key]);
      tr.insertCell().textContent = says;
    }
    const rigColours = () => {
      for (const [key] of PALETTE_ROWS) {
        const values = [].concat(rigPalette[key]);
        swatches[key].forEach((el, k) => el.value = values[k]);
      }
    };
    const rigButton = Object.assign(document.createElement("button"), {textContent: "The rig's colors", id: "toscRig"});
    rigButton.onclick = rigColours;
    section("Color palette", pt, rigButton, Object.assign(document.createElement("p"), {textContent:
      "File > Export TouchOSC layout for this patch colors its tabs with these, each tab's level and page alike. Default: the maintainer's rig's."}));
    // The layout served to TouchOSC (#583, touchosc_serve.py): on or off and its TCP port, in
    // use at once; what it is doing now (st.touchosc_serving: its port, the iPads connected).
    const serving = st.touchosc_serving, serveKept = st.touchosc.serve, serveDefault = st.touchosc_serve_default;
    const serveOn = Object.assign(document.createElement("input"), {type: "checkbox", id: "toscServe", checked: serveKept.on});
    const servePort = Object.assign(document.createElement("input"), {type: "number", min: 1024, max: 65535,
      value: serveKept.port, id: "toscServePort"});
    const serveTable = document.createElement("table");
    tr = serveTable.insertRow();
    tr.insertCell().textContent = "Serve";
    tr.insertCell().append(serveOn);
    tr.insertCell().textContent = "the running patch's layout, as TouchOSC's editor serves one";
    tr = serveTable.insertRow();
    tr.insertCell().textContent = "Port (TCP)";
    tr.insertCell().append(servePort);
    tr.insertCell().textContent = "TouchOSC's editor uses 6666";
    const serveNow = !serving ? "Not serving: no patch is running."
      : serving.error ? serving.error
      : !serving.running ? "Not serving."
      : `Serving on port ${serving.port}` + (serving.clients.length ? `, to ${serving.clients.join(", ")}.` : ": no TouchOSC connected yet.");
    section("Serve to TouchOSC", serveTable, Object.assign(document.createElement("p"), {id: "toscServeNow", textContent: serveNow}),
      Object.assign(document.createElement("p"), {textContent:
        "TouchOSC loads the layout straight from here, with nothing to export: in TouchOSC, Connections > Editor, "
        + "pick this computer (listed as MagicLumenSynth) or type its address and this port. Names and colors changed "
        + "here follow on it at once; a control added or removed sends it the whole layout again. "
        + `Default: off, port ${serveDefault.port}.`}));
    // A served page's links, each network's: the first one's QR code, and a click shows another's
    const linkRows = (into, serving, id) => {
      const code = Object.assign(document.createElement("div"), {className: "qr", id: `${id}Qr`}), marks = [];
      const show = k => {               // the k-th link's QR code: a click on the link or its button
        code.innerHTML = serving.qrs[k];
        marks.forEach((m, j) => { m.disabled = j === k; m.textContent = j === k ? "QR code shown" : "Show QR code"; });
      };
      into.append(code);
      serving.urls.forEach((url, k) => {
        const p = document.createElement("p"), link = Object.assign(document.createElement("span"), {className: "selectable", textContent: url,
          ...(k === 0 ? {id: `${id}Url`} : {})});
        p.append(link);
        if (serving.urls.length > 1) {
          link.classList.add("link");
          link.title = "Show this link's QR code";
          marks.push(Object.assign(document.createElement("button"), {className: "small", type: "button"}));
          link.onclick = marks[k].onclick = () => show(k);
          p.append(" ", marks[k]);
        }
        into.append(p);
      });
      show(0);
    };
    // The web controller (#684, web_controller.py): served on every network or not, at once; its
    // link, with the pairing code, as a QR code and as text (st.controller_serving: the host's,
    // null before frames run). Ticking the box serves, or stops, there and then, without Save, so the
    // QR code is drawn where it is scanned; New code pairs afresh, closing the pages paired with the old one.
    const wcKept = st.controller, wcBox = Object.assign(document.createElement("div"), {id: "controllerNow"});
    const wcOn = Object.assign(document.createElement("input"), {type: "checkbox", id: "controllerOn", checked: wcKept.on});
    const wcTable = document.createElement("table");
    tr = wcTable.insertRow();
    tr.insertCell().textContent = "Serve";
    tr.insertCell().append(wcOn);
    tr.insertCell().textContent = "a controller page for tablets and phones on this computer's networks, beside TouchOSC";
    // Allow editing (the builder, #688): the page's edit mode; in use at once, as Serve is. Off whenever the app starts,
    // and by itself after 30 minutes with no edit (scoobiekw/MagicLumenSynth#844): asked again while it shows ticked
    const wcEdit = Object.assign(document.createElement("input"), {type: "checkbox", id: "controllerEditing", checked: !!wcKept.editing});
    tr = wcTable.insertRow();
    tr.insertCell().textContent = "Allow editing";
    tr.insertCell().append(wcEdit);
    tr.insertCell().textContent = "its pages may move, resize, add and remove the layout's controls (Edit layout) on a computer with a mouse, not on a tablet, while no Output is on air; one page at a time. "
      + "For setting up, not for a show: it goes off after 30 minutes with no edit, and is off whenever the app starts";
    let wcWatch = 0;
    const watchEditing = () => {
      clearInterval(wcWatch);
      if (!wcEdit.checked) return;
      wcWatch = setInterval(async () => {
        if (!wcEdit.closest("dialog[open]")) return clearInterval(wcWatch);
        const now = wcEdit.disabled ? null : await api("/api/settings").catch(() => null);
        if (!now || wcEdit.disabled || now.controller.editing) return;       // disabled: a change of the user's is on its way
        wcEdit.checked = wcKept.editing = false;
        clearInterval(wcWatch);
      }, 5000);
    };
    watchEditing();
    const sayController = wc => {
      wcBox.textContent = "";
      const line = text => wcBox.append(Object.assign(document.createElement("p"), {textContent: text}));
      if (!wc) return line("Not serving: no patch is running.");
      if (wc.error) return line(wc.error);
      if (!wc.running) return line(`Not serving. Its pairing code is ${wcKept.code}.`);
      linkRows(wcBox, wc, "controller");
      // each tablet: its round trip, touch to Output (the median of its last touches) and whether its
      // screen is kept awake (scoobiekw/MagicLumenSynth#686)
      const told = c => [c.rtt_ms !== null && c.rtt_ms !== undefined ? `${Math.round(c.rtt_ms)} ms` : "",
                         c.touch_ms !== null && c.touch_ms !== undefined ? `touch to Output ${Math.round(c.touch_ms)} ms` : "",
                         c.awake === false ? "screen may sleep" : c.awake ? "screen kept awake" : ""].filter(Boolean).join(", ");
      line(wc.clients.length ? "Connected: " + wc.clients.map(c => c.peer.split(":")[0]
             + (told(c) ? ` (${told(c)})` : "")).join("; ")
           : "No controller connected yet.");
    };
    sayController(st.controller_serving);
    const wcNew = Object.assign(document.createElement("button"), {textContent: "New code", id: "controllerNewCode",
      title: "Pair with a fresh code: tablets paired with the old one must scan the QR code again"});
    const changeController = async (path, body) => {
      wcOn.disabled = wcEdit.disabled = wcNew.disabled = true;      // one change at a time: an earlier one's answer never lands last
      const r = await api(path, body).catch(e => ({ok: false, error: `The app didn't answer: ${e.message}`}));
      wcOn.disabled = wcEdit.disabled = wcNew.disabled = false;
      error.textContent = r.ok ? "" : r.error;
      if (r.ok) {
        Object.assign(wcKept, r.controller);
        sayController(r.controller_serving);
      }
      return r.ok;
    };
    wcOn.onchange = async () => {
      if (!await changeController("/api/settings", {controller: {on: wcOn.checked}})) wcOn.checked = wcKept.on;
    };
    wcEdit.onchange = async () => {
      if (!await changeController("/api/settings", {controller: {editing: wcEdit.checked}})) wcEdit.checked = !!wcKept.editing;
      watchEditing();
    };
    wcNew.onclick = () => changeController("/api/controller/code", {});
    section("Web controller", wcTable, wcBox, wcNew, Object.assign(document.createElement("p"), {textContent:
      "Scan the QR code with the tablet's camera, or type the link into its browser (Safari: Share > Add to Home Screen, "
      + "for the page full screen). The tablet must be on the same network as this computer. The link carries a pairing "
      + "code; a page without it is refused. Ticking Serve starts it at once, and unticking stops it, "
      + "without Save; Reset to defaults waits for Save. "
      + "Its port is under Connections > Ports. Default: off. "
      + "The link carries the port and the pairing code, so a link kept on a tablet (its Home Screen's too) opens nothing once "
      + `either changes: scan again. The port as it comes is ${st.defaults.controller}; until 0.3.22 it was 9013.`}));
    // The Now playing page (now_playing_page.py, scoobiekw/MagicLumenSynth#905): read-only, on a port and
    // with a code of its own, served or not at once, as the web controller is; its port waits for Save
    const npKept = st.now_playing, npBox = Object.assign(document.createElement("div"), {id: "nowPlayingNow"});
    const npOn = Object.assign(document.createElement("input"), {type: "checkbox", id: "nowPlayingOn", checked: npKept.on});
    const npPort = Object.assign(document.createElement("input"), {type: "number", id: "nowPlayingPort", min: 1024, max: 65535, value: npKept.port});
    const npTable = document.createElement("table");
    tr = npTable.insertRow();
    tr.insertCell().textContent = "Serve";
    tr.insertCell().append(npOn);
    tr.insertCell().textContent = "a page of the running clips and their time remaining, for others on this computer's networks to read";
    tr = npTable.insertRow();
    tr.insertCell().textContent = "Port (TCP)";
    tr.insertCell().append(npPort);
    const sayNowPlaying = np => {
      npBox.textContent = "";
      const line = text => npBox.append(Object.assign(document.createElement("p"), {textContent: text}));
      if (!np) return line("Not serving: no patch is running.");
      if (np.error) return line(np.error);
      if (!np.running) return line("Not serving.");
      linkRows(npBox, np, "nowPlaying");
      line(np.viewers ? `Open on ${np.viewers} device${np.viewers === 1 ? "" : "s"}.` : "Nobody has it open yet.");
      (np.timers || []).forEach((t, k) => {     // each Countdown's own code, straight to its stage timer
        npBox.append(Object.assign(document.createElement("h4"), {textContent: `Stage timer: ${t.name}`}));
        linkRows(npBox, t, `stageTimer${k}`);
      });
    };
    sayNowPlaying(st.now_playing_serving);
    const npNew = Object.assign(document.createElement("button"), {textContent: "New code", id: "nowPlayingNewCode",
      title: "The link given out so far stops working: whoever has it must scan the QR code again"});
    const changeNowPlaying = async (path, body) => {
      npOn.disabled = npNew.disabled = true;      // one change at a time, as the web controller's
      const r = await api(path, body).catch(e => ({ok: false, error: `The app didn't answer: ${e.message}`}));
      npOn.disabled = npNew.disabled = false;
      error.textContent = r.ok ? "" : r.error;
      if (r.ok) { Object.assign(npKept, r.now_playing); sayNowPlaying(r.now_playing_serving); }
      return r.ok;
    };
    npOn.onchange = async () => {
      if (!await changeNowPlaying("/api/settings", {now_playing: {on: npOn.checked, port: npPort.value}})) npOn.checked = npKept.on;
    };
    npNew.onclick = () => changeNowPlaying("/api/now_playing/code", {});
    section("Now playing page", npTable, npBox, npNew, Object.assign(document.createElement("p"), {textContent:
      "Give this QR code to the people who call cues by the clips: it opens on any phone or computer on the same network. "
      + "They can only read it. Its code is not the web controller's, and can't open or play the controller. New code stops "
      + "the links given out so far. Ticking Serve starts it at once, and unticking stops it, without Save; a changed port "
      + `waits for Save. Default: off, port ${st.now_playing_default.port}.`}));
    const palette = () => Object.fromEntries(PALETTE_ROWS.map(([key]) =>
      [key, Array.isArray(rigPalette[key]) ? swatches[key].map(el => el.value) : swatches[key][0].value]));
    box.append(error);                              // under the tabs: seen whichever is open
    openTab(settingsTabAt(at, localStorage.getItem(KEPT)));
    const save = async () => {
      const ports = Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value]));
      const frame_rate = {rate: rate.value === st.auto ? st.auto : Number(rate.value), headroom: Number(headroom.value) / 100,
                          viewers: viewerFps.value};       // "" is refused, not 0
      const history = {budget_gb: Number(budget.value)};
      const r = await api("/api/settings", {ports, frame_rate, history, quality: {level: quality.value},
                                            blackout: {beats: blackoutBeats.value},    // "" is refused, not 0
                                            thumbnails: {on_air: thumbsOnAir.checked}, full_screen: {spare: spareFrame.checked}, osc_names: {use_0_3: oldNames.checked},
                                            pulse: {on: pulseOn.checked, host: pulseHost.value, port: pulsePort.value,
                                                    addresses: Object.fromEntries(Object.entries(pulseAddresses).map(([k, el]) => [k, el.value]))},
                                            touchosc: {palette: palette(), serve: {on: serveOn.checked, port: servePort.value}},
                                            controller: {on: wcOn.checked}, now_playing: {on: npOn.checked, port: npPort.value}});
      const serveError = r.touchosc_serving && r.touchosc_serving.error ? ` But: ${r.touchosc_serving.error}.` : "";
      const wcError = r.controller_serving && r.controller_serving.error ? ` But: ${r.controller_serving.error}.` : "";
      const npError = r.now_playing_serving && r.now_playing_serving.error ? ` But: ${r.now_playing_serving.error}.` : "";
      const saved = "Saved. The frame rate, Viewers' fps, quality, thumbnails, Full Screen's spare frame, OSC addresses, Blackout fade, Pulse, history budget, TouchOSC serving, the web controller and the Now playing page are in use now, and the next TouchOSC layout exported takes the colors; changed ports take effect the next time MagicLumenSynth starts." + serveError + wcError + npError;
      if (r.ok && sf && !samePath(shaders.input.value.trim() || sf.default, sf.path))
        return shaderFolderDialog(sf, shaders.input.value.trim(), saved);
      if (r.ok) return dialog("Settings", saved);
      error.textContent = r.error;                  // the dialog again, as typed, saying what's wrong
      const at = {ports: "Ports", frame_rate: "Frame rate", history: "History memory", quality: "Quality", thumbnails: "Thumbnails", full_screen: "Full Screen", osc_names: "OSC addresses",
                  blackout: "Blackout", pulse: "Pulse", touchosc: "Color palette", controller: "Web controller", now_playing: "Now playing page"}[r.field];
      if (at) openTab(settingsTabAt(at));           // at the tab of the setting at fault
      show();
    };
    const defaults = () => {
      for (const k in inputs) inputs[k].value = st.defaults[k];
      rate.value = String(st.frame_rate_defaults.rate);
      sayRate();
      headroom.value = Math.round(st.frame_rate_defaults.headroom * 100);
      viewerFps.value = st.frame_rate_defaults.viewers;
      budget.value = st.history_defaults.budget_gb;
      blackoutBeats.value = st.blackout_default.beats;
      pulseOn.checked = pd.on;
      pulseHost.value = pd.host;
      pulsePort.value = pd.port;
      for (const k in pulseAddresses) pulseAddresses[k].value = pd.addresses[k];
      quality.value = st.quality_default.level;
      sayQuality();
      thumbsOnAir.checked = st.thumbnails_default.on_air;
      spareFrame.checked = st.full_screen_default.spare;
      oldNames.checked = st.osc_names_default.use_0_3;
      rigColours();
      serveOn.checked = serveDefault.on;
      servePort.value = serveDefault.port;
      wcOn.checked = false;
      npOn.checked = st.now_playing_default.on;
      npPort.value = st.now_playing_default.port;
      if (sf) shaders.input.value = sf.default;
      show();
    };
    const show = () => dialog("Settings", box, [["Save", save], ["Reset to defaults", defaults], ["Cancel", null]]);
    show();
  }
  // File > Settings > Keys (#454, docs/adr/0010): every Action under its Scope, with a search; its
  // keys as chips: click one to press another in its place, × clears it, + adds one by pressing it.
  // A family (Preview input n) chooses only its modifier. Each change is the host's (POST
  // /api/keys: keys.edited): kept in the settings at once, as only the changes from the Profile,
  // and in use in this window now (keyBindings.set) and in the others with their next menu. A key
  // another Action of the Scope has asks to move it (Move / Cancel); a Fixed key is refused. No undo.
  // Mouse navigation (#455): four choices, each a list of options, kept and applied as keys are.
  // The Profile (#456) is chosen at the top: switching keeps the changes on top. A change that took
  // another Action's key from the Profile (an inherited conflict) is red on both rows, with a badge.
  async function keysPage() {
    let model = await api("/api/keys"), query = "", ask = null, said = null, told = null, waiting = null;   // waiting: the chip pressed; told: Export's or Import's result
    const d = $("keysDialog") || document.body.appendChild(Object.assign(document.createElement("dialog"), {id: "keysDialog"}));
    d.textContent = "";
    const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props || {}); n.append(...kids); return n; };
    const search = el("input", {type: "search", placeholder: "Search actions and keys", id: "keysSearch"});
    const rows = el("div", {className: "keys-rows"});
    const resetAll = el("button", {textContent: "Reset all", title: "Every Action's keys and the Mouse navigation back to the Profile's"});
    const close = el("button", {textContent: "Close"});
    const exportKeys = el("button", {textContent: "Export…", title: "Save the Profile's name and your changes as a file (#457)"});
    const importKeys = el("button", {textContent: "Import…", title: "Replace the Profile and your changes with a keys file's"});
    const profile = el("select", {id: "keysProfileChoice", title: "The keys and mouse your changes are kept on top of"});
    profile.onchange = () => edit("profile", {action: "profile", profile: profile.value});
    d.append(el("h2", {textContent: "Keys"}),
             el("div", {className: "keys-profile"}, el("label", {textContent: "Profile "}, profile),
                el("span", {className: "dim", id: "keysProfile"})),
             el("div", {className: "bad", id: "keysInherited"}), search, rows,
             el("div", {className: "actions"}, exportKeys, importKeys, resetAll, close));
    const stop = () => { waiting = null; keyBindings.capture(null); };
    close.onclick = () => { stop(); d.close(); };
    d.onclose = stop;
    search.oninput = () => { query = search.value.toLowerCase(); draw(); };
    resetAll.onclick = () => { ask = {id: "*", text: "Every Action's keys and the Mouse navigation back to the Profile's?", yes: "Reset all",
                                      go: () => edit("reset_all", {})}; draw(); };
    exportKeys.onclick = async () => {
      stop();
      const r = await api("/api/keys", {op: "export"}).catch(e => ({ok: false, error: String(e)}));
      ask = said = told = null;
      if (!r.ok) said = {id: "*", text: r.error};
      else if (winApi() && winApi().save_keys_file) {
        const saved = await winApi().save_keys_file(r.file, r.text);
        if (saved && saved.ok) told = `Exported to ${saved.path}`;
        else if (saved) said = {id: "*", text: saved.error};
      } else {
        const a = Object.assign(document.createElement("a"), {download: r.file,
          href: URL.createObjectURL(new Blob([r.text], {type: "application/json"}))});
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        told = `Exported as ${r.file}`;
      }
      draw();
    };
    importKeys.onclick = async () => {
      stop();
      let text;
      if (winApi() && winApi().open_keys_file) {
        const r = await winApi().open_keys_file();
        if (!r) return;
        if (!r.ok) { ask = told = null; said = {id: "*", text: r.error}; return draw(); }
        text = r.text;
      } else text = await pickTextFile();
      if (text == null) return;
      said = told = null;
      ask = {id: "*", text: "Replace your Profile and every change of yours (keys and mouse) with the file's?", yes: "Import",
             go: async () => {
               const r = await edit("import", {text});
               if (!r.ok) return;
               const n = r.skipped.length;
               told = "Imported." + (r.fell_back ? ` This version has no Profile "${r.fell_back}", so your changes are on top of ${model.profile}.` : "")
                 + (n ? ` Left out, as this version can't use ${n === 1 ? "it" : "them"}: ${r.skipped.map(s => `${s.what} (${s.why})`).join("; ")}.` : "");
               draw();
             }};
      draw();
    };
    async function edit(op, more) {
      stop();
      const r = await api("/api/keys", {op, ...more}).catch(e => ({ok: false, error: String(e)}));
      ask = said = told = null;
      if (r.ok) {
        model = r.keys; keyBindings.set(r.table);
        if (r.mouse) { mouseNavigation(r.mouse); mouseNavHeld = performance.now() + 1000; }    // this window's graph at once
      }
      else if (r.taken) ask = {id: more.action, text: r.error, yes: "Move", go: () => edit(op, {...more, move: true})};
      else said = {id: more.action || "*", text: r.error};
      draw();
      return r;
    }
    function press(button, row, old) {           // the next key pressed is bound (in old's place)
      const was = button.textContent;
      const back = () => { stop(); button.textContent = was; button.classList.remove("capturing"); };
      button.textContent = "Press a key… (Esc: none)";
      button.classList.add("capturing");
      waiting = button;
      // a click elsewhere: no key, and that click still does what it does (no redraw under it)
      button.onblur = () => { if (waiting === button) back(); };
      keyBindings.capture(b => edit("add", {action: row.id, binding: b, ...(old ? {old} : {})}), back);
      button.focus();
    }
    const found = (row, group) => !query || query.split(/\s+/).every(w =>
      (row.label + " " + group.name + " " + row.keys.map(k => k.shown).join(" ")).toLowerCase().includes(w));
    function draw() {
      profile.textContent = "";
      for (const p of model.profiles) profile.append(new Option(p.name, p.name));
      profile.value = model.profile;
      const about = model.profiles.find(p => p.name === model.profile);
      $("keysProfile").textContent = ` ${about ? about.about + ". " : ""}Your changes are kept on top of it, `
        + "also when you switch; Reset brings back the Profile's.";
      $("keysInherited").textContent = model.inherited ? `\u26a0 ${model.inherited} key conflict${model.inherited > 1 ? "s" : ""}`
        + " from the Profile: a change of yours took another Action's key (red below). Give that Action another key, or Reset yours." : "";
      rows.textContent = "";
      if (said) said.shown = false;
      if (ask && ask.id === "*") rows.append(prompt());
      const top = el("div", {className: "bad"});        // an error whose row isn't shown (Reset all's, a search's)
      rows.append(top);
      for (const group of model.groups) {
        const shown = group.actions.filter(r => found(r, group));
        if (!shown.length) continue;
        const t = el("table", {className: "keys-table"});
        t.dataset.scope = group.scope;
        rows.append(el("h3", {textContent: group.name}), t);
        for (const row of shown) {
          const tr = t.insertRow();
          tr.dataset.action = row.id;
          tr.classList.toggle("changed", row.changed);
          tr.classList.toggle("inherited", !!(row.lost.length || (row.takes || []).length));
          const what = tr.insertCell();
          what.append(el("div", {textContent: row.label}));
          for (const n of row.notes) what.append(el("div", {className: "dim", textContent: n}));
          for (const c of row.conflicts.concat(row.lost.map(k => `${k}: taken by a change of yours, so this has no key there`), row.takes || []))
            what.append(el("div", {className: "bad", textContent: c}));
          if (said && said.id === row.id) { what.append(el("div", {className: "bad", textContent: said.text})); said.shown = true; }
          tr.insertCell().append(row.family ? modifier(row) : chips(row));
          const reset = el("button", {className: "small", textContent: "Reset", title: "The Profile's keys for this Action again"});
          reset.style.visibility = row.changed ? "" : "hidden";      // its place kept: the chips don't move
          reset.onclick = () => edit("reset", {action: row.id});
          tr.insertCell().append(reset);
          if (ask && ask.id === row.id) t.insertRow().insertCell().append(prompt());
        }
      }
      mouseRows();
      if (said && !said.shown) top.textContent = said.text;
      if (told) top.after(el("div", {className: "dim", id: "keysTold", textContent: told}));
      rows.append(el("h3", {textContent: "Fixed keys"}));
      const fixed = el("table", {className: "keys-table dim"});
      for (const [k, says] of model.fixed) { const tr = fixed.insertRow(); tr.insertCell().textContent = k; tr.insertCell().textContent = says; }
      rows.append(fixed, el("p", {className: "dim", textContent: "Fixed keys can't be changed, and can't be bound where they act."}));
    }
    function mouseRows() {                    // Mouse navigation (#455): a list for each choice, and its Reset
      const shown = (model.mouse || []).filter(c => !query || query.split(/\s+/).every(w =>
        ("mouse navigation " + c.label + " " + c.options.map(o => o.shown).join(" ")).toLowerCase().includes(w)));
      if (!shown.length) return;
      const t = el("table", {className: "keys-table", id: "keysMouse"});
      rows.append(el("h3", {textContent: "Mouse navigation"}), t);
      for (const c of shown) {
        const tr = t.insertRow();
        tr.dataset.mouse = c.id;
        tr.classList.toggle("changed", c.changed);
        const what = tr.insertCell();
        what.append(el("div", {textContent: c.label}));
        if (said && said.id === "mouse:" + c.id) { what.append(el("div", {className: "bad", textContent: said.text})); said.shown = true; }
        const sel = el("select", {title: `${c.label}: how the node graph answers the mouse`});
        for (const o of c.options) sel.append(new Option(o.shown, o.value));
        sel.value = c.value;
        sel.onchange = () => edit("mouse", {action: "mouse:" + c.id, choice: c.id, option: sel.value});
        tr.insertCell().append(sel);
        const reset = el("button", {className: "small", textContent: "Reset", title: "The Profile's choice again"});
        reset.style.visibility = c.changed ? "" : "hidden";
        reset.onclick = () => edit("mouse", {action: "mouse:" + c.id, choice: c.id, option: null});
        tr.insertCell().append(reset);
      }
      rows.append(el("p", {className: "dim", textContent: "Mouse navigation is the node graph's; the Selection modifiers work on the Outputs window's stage too."}));
    }
    function prompt() {                       // Move it here? / Reset all? (Cancel: nothing changes)
      const yes = el("button", {textContent: ask.yes}), no = el("button", {textContent: "Cancel"});
      yes.onclick = ask.go;
      no.onclick = () => { ask = null; draw(); };
      return el("div", {className: "keys-ask"}, ask.text + " ", yes, " ", no);
    }
    function chips(row) {
      const span = el("span", {className: "keys-chips"});
      for (const k of row.keys) {
        const chip = el("button", {className: "small keychip", textContent: k.shown, title: "Press another key in its place"});
        chip.onclick = () => press(chip, row, k.binding);
        const clear = el("button", {className: "small keyclear", textContent: "×", title: `Clear ${k.shown}`});
        clear.onclick = () => edit("clear", {action: row.id, binding: k.binding});
        span.append(el("span", {className: "keychipbox"}, chip, clear));
      }
      if (!row.keys.length) span.append(el("span", {className: "dim", textContent: "none (off) "}));
      const add = el("button", {className: "small keyadd", textContent: "+", title: "Add a key: press it"});
      add.onclick = () => press(add, row, null);
      span.append(add);
      return span;
    }
    function modifier(row) {                  // a family: its modifier, then any digit 1-9
      const sel = el("select", {title: "The modifier held with a digit 1 – 9"});
      for (const m of model.family_modifiers) sel.append(new Option(m.shown, m.value));
      sel.append(new Option("none (off)", "off"));
      sel.value = row.modifier === null ? "off" : row.modifier;
      sel.onchange = () => edit("family", {action: row.id,
        binding: sel.value === "off" ? null : (sel.value ? sel.value + "+" : "") + "1-9"});
      return sel;
    }
    draw();
    if (!d.open) d.showModal();
    search.focus();
  }
  // Whether two folder paths name one folder, as far as their text says: Windows' ignore case, and
  // a trailing separator or quotes around one change nothing.
  function samePath(a, b) {
    const windows = /^[A-Za-z]:|^\\\\/.test(b);       // a drive letter or a share: Windows' path
    const norm = p => { p = p.replace(/^"|"$/g, "").replace(/[\\/]+$/, ""); return windows ? p.toLowerCase().replace(/\//g, "\\") : p; };
    return norm(a) === norm(b);
  }
  // A new Shaders folder (settingsDialog): move what the old one holds into it, or leave that
  // where it is and start with what the new one holds; then the shaders are looked for there.
  function shaderFolderDialog(sf, path, saved) {
    const to = path || sf.default;
    const go = async move => {
      const r = await api("/api/shaders_folder", {path, move});
      if (!r.ok) return dialog("Shaders folder", `${saved} The Shaders folder wasn't changed: ${r.error}`);
      const left = r.left.length ? ` ${r.left.length} file(s) couldn't be moved (one already there, or in use) and stay in ${sf.path}.` : "";
      dialog("Shaders folder", `${saved} Shaders and plugins are kept in ${r.root} now`
        + (move ? `: ${r.moved} file(s) moved there.${left}` : "."));
    };
    dialog("Shaders folder", `Keep shaders and plugins in ${to} from now on. Move what is in ${sf.path} there, or leave it where it is and start with what ${to} holds? Patches name their shaders, not where they are, so they find the ones moved.`,
      [["Move them", () => go(true)], ["Leave them", () => go(false)], ["Cancel", () => dialog("Settings", `${saved} The Shaders folder is still ${sf.path}.`)]]);
  }
  async function done(r) {
    if (r && r.ok === false) dialog("That didn't work", r.error || "It didn't work.");
    return r;
  }
  // A bundled patch says what it teaches as it opens (bundled.about), with a way to its guide.
  const aboutPatch = name => r => {
    const about = r && r.ok && r.about;
    if (!about || !about.description) return r;
    const actions = [["Close", null]];
    if (about.guide) actions.unshift(["Read the guide", () => api("/api/patch/guide", {name})]);
    dialog(name, Object.assign(document.createElement("p"), {className: "about", textContent: about.description}), actions);
    return r;
  };
  async function saveAs(name) {
    name = prompt("Save the patch as:", name || (STATE && STATE.patch_name) || "");
    if (name === null) return;
    let r = await api("/api/patch/save", {name});
    if (r.ok === false && r.exists) {
      if (!confirm(`There is a patch called "${r.exists}" already. Replace it?`)) return;
      r = await api("/api/patch/save", {name, overwrite: true});
    }
    return done(r);
  }
  const ACTIONS = {
    patch_new: () => api("/api/patch/new", {}).then(done),
    patch_open: a => api("/api/patch/open", {name: a.name, bundled: !!a.bundled}).then(done).then(aboutPatch(a.name)),
    open_file: async () => { if (winApi()) done(await winApi().open_patch_file()); },
    save: async () => {           // where it was opened from or last saved to, after a restart too
      const r = await api("/api/patch/save", {again: true});
      return r.unnamed ? ACTIONS.save_as() : done(r);
    },
    save_as: async () => winApi() ? done(await winApi().save_patch_file()) : saveAs(),    // the system's dialog
    download: async a => {        // the app window has no downloads folder: ask where to save it
      if (!winApi()) { location.href = a.url; return; }
      const r = await done(await winApi().save_touchosc_layout());
      if (r && r.ok) dialog("TouchOSC layout saved", r.path);
    },
    touchosc_patch: async a => {    // #398, #534: its Perform view on the strip; its Groups' Controls, Routers' and Matrices' basics on pages
      const routing = ((STATE && STATE.instances) || []).filter(i => i.matrix || isBusRouter(i)).length;
      const shown = routing + ((STATE && STATE.perform) || []).length
        + ((STATE && STATE.graph && STATE.graph.groups) || []).reduce((n, g) => n + (g.controls || []).length, 0);
      if (!shown) {
        dialog("Nothing to export yet", "The TouchOSC layout holds each Bus router's and Matrix's basic controls, the Perform view's "
          + "controls and the Controls each Group shows. Right-click a parameter > Show in Perform view (or Show in Group controls), then export again.");
        return;
      }
      if (!winApi()) { location.href = a.url; return; }
      const r = await done(await winApi().save_touchosc_patch_layout(STATE && STATE.patch_name));
      // #534: pages over a strip that stays on screen; nothing is dropped for want of room
      const pages = r && r.pages ? r.pages : [];
      if (r && r.ok) dialog("TouchOSC layout saved", `${r.path}\n${r.laid_out} control${r.laid_out === 1 ? "" : "s"}`
        + (pages.length ? ` on ${pages.length} page${pages.length === 1 ? "" : "s"} (${pages.join(", ")}) and the strip` : " on the strip")
        + (r.left_out.length ? `; left out (text): ${r.left_out.map(x => x.join("/")).join(", ")}` : "")
        + ((r.notes || []).length ? `\nNot shown yet of the edited layout: ${r.notes.join("; ")}` : ""));   // #838: the builder's edits the file can't show
    },
    quit: () => api("/api/quit", {}),
    delete_selected: () => { if (window.graphRemoveSelected) window.graphRemoveSelected(); },
    rename_selected: () => { if (window.graphRename) window.graphRename(); },
    graph_copy: () => { if (window.graphCopy) window.graphCopy(); },
    graph_paste: () => { if (window.graphPaste) window.graphPaste(false); },
    graph_paste_inputs: () => { if (window.graphPaste) window.graphPaste(true); },
    graph_duplicate: () => { if (window.graphDuplicate) window.graphDuplicate(); },
    graph_group: () => { if (window.graphGroup) window.graphGroup(); },
    graph_ungroup: () => { if (window.graphUngroup) window.graphUngroup(); },
    group_import: async () => {
      const r = await importGroupFile();
      if (r && r.ok) dialog("Group imported", `${r.name} is in the Group library (Window > Group library).`);
      else if (r) done(r.exists ? {ok: false, error: `There is a Group called "${r.exists}" already.`} : r);
    },
    group_export: a => exportGroupFile(a.name).then(done),
    presets_import: async () => {    // #146: added, a name in use renamed, none overwritten
      const win = winApi();
      let text;
      if (win && win.open_presets_file) {
        const r = await win.open_presets_file();
        if (!r || !r.ok) return done(r);
        text = r.text;
      } else text = await pickTextFile();
      if (text == null) return;
      const r = await done(await api("/api/presets", {action: "import", text}));
      if (!r || !r.ok) return;
      const renamed = r.imported.filter(p => p.as !== p.name);
      const n = r.imported.length;
      dialog("Presets imported", `${n} Preset${n === 1 ? "" : "s"} added.`
        + (renamed.length ? ` Renamed, as the name was in use: ${renamed.map(p => `${p.name} → ${p.as} (${p.module})`).join(", ")}.` : "")
        + (r.skipped.length ? ` Skipped, as this copy has no such module: ${r.skipped.map(s => `${s.module} (${s.presets})`).join(", ")}.` : ""));
    },
    presets_export: async () => {
      const r = await done(await api("/api/presets", {action: "export"}));
      if (!r || !r.ok) return;
      const win = winApi();
      if (win && win.save_presets_file) {
        const saved = await done(await win.save_presets_file(r.file, r.text));
        if (saved && saved.ok) dialog("Presets exported", saved.path);
        return;
      }
      const a = Object.assign(document.createElement("a"), {download: r.file,
        href: URL.createObjectURL(new Blob([r.text], {type: "application/json"}))});
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    },
    copy_narrowed_ranges: async () => {
      const r = await done(await api("/api/narrowed_ranges"));
      if (!r || !r.ok) return;
      if (!r.text) return dialog("Narrowed ranges", "This patch narrows no parameter's Min/Max.");
      const copied = await copyText(r.text);
      dialog(copied ? "Narrowed ranges copied" : "Narrowed ranges: select the text to copy it", r.text);
    },
    graph_fit: () => { if (window.graphFit) window.graphFit(); },
    graph_find: () => { if (window.graphFind) window.graphFind(); },
    graph_tidy: () => { if (window.graphTidy) window.graphTidy(); },
    graph_undo: () => { if (window.graphUndo) window.graphUndo(); },
    graph_redo: () => { if (window.graphRedo) window.graphRedo(); },
    edit_lock: a => api("/api/edit_lock", {locked: !!a.locked}).then(done),
    midi_learn: () => showMidiLearn(!midiLearnShown()),
    midi_input: a => switchInput("midi", a.on),
    osc_input: a => switchInput("osc", a.on),
    dmx_input: a => switchInput("dmx", a.on),
    interface_size: async a => {
      const r = await done(await api("/api/settings", {interface: {size: a.size}}));
      if (r && r.ok) { interfaceSize(r.interface); uiHeld = performance.now() + 1000; }
      refresh();
    },
    canvas: a => api("/api/canvas", {width: a.width, height: a.height}).then(done),
    canvas_custom: a => canvasDialog(a.width, a.height),
    canvas_wizard: () => canvasWizard(),
    stage_white: () => { $("stageWhitePop").hidden = false; $("stageWhite").focus(); },
    full_preview: a => {
      if (winApi()) return winApi().full_preview(a.output, a.mode, a.screen === undefined ? null : a.screen);
      window.open(`/full?output=${encodeURIComponent(a.output)}`, "lumensynth-full");
    },
    controller: async () => {
      const r = await done(await api("/api/controller/window", {}));
      if (!r || !r.ok) return;
      if (winApi()) return winApi().controller(r.url);
      window.open(r.url, "lumensynth-controller");
    },
    layout_editor: async () => {
      const r = await done(await api("/api/controller/editor", {}));
      if (!r || !r.ok) return;
      if (winApi()) return winApi().layout_editor(r.url);
      window.open(r.url, "lumensynth-layout-editor");
    },
    full_preview_close: () => winApi() && winApi().full_preview_close(),
    projector: a => api("/api/edit", {edits: [{op: "map_screen", id: a.id, screen: a.screen}]}).then(done),
    projector_identify: () => api("/api/mapping", {action: "identify"}).then(done),
    mapping_full: () => mappingPane.setFull(!mappingPane.full),
    fullscreen: () => {
      if (winApi()) return winApi().fullscreen(WINDOW);
      if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen();
    },
    pane_to_window: a => api("/api/layout", {op: "window", pane: a.pane, window: a.window}).then(done),
    show_pane: a => api("/api/layout", {op: a.show ? "show" : "hide", pane: a.pane}).then(done),
    show_window: a => api("/api/layout", {op: "show_window", window: a.window}).then(done),
    hide_window: a => api("/api/layout", {op: "hide_window", window: a.window}).then(r => { if (r.ok && !inApp()) window.close(); return done(r); }),
    layout_reset: () => api("/api/layout", {op: "reset"}).then(done),
    focus_window: a => winApi() && winApi().focus_window(a.window),
    close_window: a => api("/api/layout", {op: "close_window", window: a.window}).then(r => { if (r.ok && !inApp()) window.close(); }),
    osc_help: () => dialog("OSC addresses", oscHelp()),
    shortcuts: () => {
      const t = document.createElement("table");
      for (const row of model.shortcuts) {
        const tr = t.insertRow();
        if (row.length === 1) {               // a heading: ["Performing"]
          tr.append(Object.assign(document.createElement("th"), {colSpan: 2, textContent: row[0]}));
          continue;
        }
        tr.insertCell().textContent = row[0]; tr.insertCell().textContent = row[1];
      }
      // an inherited conflict (#456): menu.shortcuts starts those rows with its badge, shown red
      for (const tr of t.rows) if (tr.textContent.startsWith("\u26a0")) tr.classList.add("bad");
      dialog("Keyboard shortcuts", t, [["Change…", () => keysPage()], ["Close", null]]);
    },
    settings: () => settingsDialog(),
    add_shader: () => shaderDialog(),
    paste_shader: () => pasteShaderDialog(),
    ffgl_plugins: () => pluginsDialog(),
    import_shaders: () => importDialog(),
    rescan_shaders: () => api("/api/ffgl", {action: "rescan"}),
    check_updates: async () => {
      dialog("Updates", "Checking for updates…");
      const u = await updates.checkNow();
      $("dialog").close();
      if (u.available) dialog("Updates", updates.describe(u),
        (u.can_install ? [["Install & restart", updates.install]] : []).concat([["Release page", updates.openPage], ["Later", null]]));
      else dialog("Updates", u.error || `You have the latest version (${u.current}).`);
    },
    check_updates_on_start: a => api("/api/update/settings", {check_on_start: a.on}).then(refresh),
    // The window opens it; the browser can't, so it says where it is (#347).
    log_folder: async () => {
      const where = () => dialog("Log folder", `The log is lumensynth.log in\n${CFG.log_folder}\nAttach it when you report a problem.`);
      if (!(winApi() && winApi().show_log_folder)) return where();
      try { await winApi().show_log_folder(); } catch (e) { where(); }     // no file manager to open it
    },
    // Its support links (support.py, #606) open in the system's browser through the app, which
    // opens only the URLs it gave, so a link never opens inside the app window.
    about: () => {
      const body = document.createElement("div");
      body.append(Object.assign(document.createElement("pre"), {textContent: [`MagicLumenSynth ${CFG.version}`,
        `Renderer: ${(STATE && STATE.renderer) || CFG.host_error || "none"}`, `Settings folder: ${CFG.settings_folder}`,
        `Log folder: ${CFG.log_folder}`,
        "", "NDI In uses the NDI runtime installed on this computer (https://ndi.link/NDIRedistV6).",
        "NDI® is a registered trademark of Vizrt NDI AB (https://ndi.video).",
        "OMT In and OMT Out use libomt, Open Media Transport's library (MIT; https://openmediatransport.org),",
        "downloaded when first used into the settings folder."].join("\n")}));
      const support = Object.assign(document.createElement("p"), {className: "about support"});
      support.append(CFG.support.line, document.createElement("br"));
      CFG.support.links.forEach((link, i) => {
        const a = Object.assign(document.createElement("a"), {href: link.url, textContent: link.label, title: link.url});
        a.dataset.support = link.which;
        a.onclick = e => { e.preventDefault(); api("/api/support/open", {which: link.which}); };
        support.append(...(i ? [" · ", a] : [a]));
      });
      body.append(support);
      dialog("About MagicLumenSynth", body);
      $("dialogActions").querySelector("button").focus();      // Close, as before, not the first link
    },
  };
  async function start() {
    await load();
    drawTops();
    setInterval(() => { if (!open.length) load().then(drawTops).catch(() => {}); }, 1000);
    addEventListener("keydown", onKey, true);
    addEventListener("keyup", onKeyUp, true);
    addEventListener("mousedown", () => { altAlone = false; }, true);     // Alt+drag pans the node graph (#260)
    addEventListener("mousedown", e => { if (open.length && !e.target.closest(".menu") && !bar().contains(e.target)) closeAll(); });
    addEventListener("blur", closeAll);
  }
  window.menuReport = () => tops.map(t => t.textContent);
  const refresh = () => { if (model && !open.length) load().then(drawTops).catch(() => {}); };   // the layout changed
  // A menu at (x, y) that isn't the menu bar's (the node graph's right-click): items as the
  // menu bar's, {label, items} for a submenu, {label, fn} for one that runs fn. opts.search:
  // typing filters every item at any depth (menuSearch), Enter chooses the best match.
  function popup(items, x, y, opts) {
    closeMenus();
    if (opts && opts.search) search = {all: items, query: "", x, y};
    show(items, x, y, null);
  }
  return {start, refresh, popup, dialog, editShaderCode, runAction, settings: settingsDialog};
})();
