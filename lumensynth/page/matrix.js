// ---------------------------------------------------------------- Matrix pane
// The Matrix pane (layout.py's "matrix", in a patch with a Matrix) shows one Matrix's grid: the one
// last selected in a node graph (or with Show grid in the Parameters pane), else the one it showed,
// else the patch's first; with more than one, its menu picks another, for this window. It docks
// and tabs like any pane; Pop out sends it to a window of its own (as dragging it out of the window
// does), Dock brings it back below the Parameters, and the layout keeps where it was and that
// window's size.
// The cells grow with the pane, from 20 px up to CFG.matrix.max_cell, so the grid fills it.
const matrixPane = (() => {
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  let box, nameEl, pick, summary, warn, showAll, filterBox, dock, salvoSlot, filterSlot, scroll, midi, none;
  let mid = null, seen = null, salvos = null, filterSets = null, sig = "", midiSig = "", pickSig = "", state = null;
  let naming = false, latest = null;        // an output's name being typed: no redraw till it closes, then the latest
  function build() {
    box = el("div", {className: "box", id: "matrix"});
    box.append(el("h2", {textContent: "Matrix"}));
    const head = el("div", {className: "matrix-head"});
    nameEl = el("h3");
    pick = el("select", {title: "Which Matrix this pane shows"});
    pick.onchange = () => { mid = pick.value; sig = ""; if (state) update(state); };
    summary = el("span", {className: "summary"});
    warn = el("span", {className: "warn"});
    showAll = el("input", {type: "checkbox"});
    const all = el("label", {title: "Show the hidden inputs and outputs too"});
    all.append(showAll, " show all");
    showAll.onchange = () => { sig = ""; if (state) update(state); };
    // Filter (#640): the grid edits which Sources each output's own panel offers, a click checking
    // or unchecking a cell instead of routing; the Filter applies whether or not this is ticked
    filterBox = el("input", {type: "checkbox"});
    const filt = el("label", {className: "filter-mode",
                              title: "Edit the Filter: untick a Source and that output no longer offers it, here or on a controller, or takes it. One it shows now stays until you change it"});
    filt.append(filterBox, " filter");
    filterBox.onchange = () => { sig = ""; if (state) update(state); };
    dock = el("button", {className: "small"});
    dock.onclick = () => api("/api/layout", dockOp());
    head.append(nameEl, pick, summary, warn, filt, all, dock);
    salvoSlot = el("div");
    filterSlot = el("div");
    scroll = el("div", {className: "matrix"});
    midi = el("div", {className: "matrix-midi midi-buttons"});
    none = el("div", {className: "none", textContent: "No Matrix in this patch"});
    box.append(head, salvoSlot, filterSlot, scroll, midi, none);
    new ResizeObserver(fit).observe(scroll);
    $("parked").append(box);                // a pane: tiles places it
  }
  const windowOf = (layout, pane) => {      // the window showing a pane, or null
    const has = n => n && (n.pane === pane || (n.tabs || []).includes(pane) || (n.children || []).some(has));
    const w = layout.windows.find(w => has(w.root));
    return w ? w.id : null;
  };
  const layoutOf = s => s.layout || CFG.layout.default;
  function dockOp() {                       // in the main window: out to one of its own; else back below the Parameters
    const layout = layoutOf(state);
    if (windowOf(layout, "matrix") === "main") return {op: "window", pane: "matrix", window: null};
    return windowOf(layout, "parameters") === "main" ? {op: "move", pane: "matrix", to: "parameters", side: "bottom"}
                                                            : {op: "window", pane: "matrix", window: "main"};
  }
  function follow(s) {
    const all = s.instances.filter(i => i.matrix);
    const sel = s.selection;
    if (sel && sel.n !== seen) {
      seen = sel.n;
      if (all.some(i => i.id === sel.instance) && sel.instance !== mid) { mid = sel.instance; sig = ""; }
    }
    if (!all.some(i => i.id === mid)) { mid = all.length ? all[0].id : null; sig = ""; }
    const names = JSON.stringify(all.map(i => [i.id, i.name]));
    if (names !== pickSig) {
      pickSig = names;
      pick.replaceChildren(...all.map(i => new Option(i.name, i.id)));
    }
    pick.value = mid || "";
    pick.hidden = all.length < 2;
    return all.find(i => i.id === mid) || null;
  }
  function update(s) {
    if (!box) build();
    state = s;
    const inst = follow(s);
    none.hidden = !!inst;
    for (const e of [summary, warn, showAll.parentNode, filterBox.parentNode, salvoSlot, filterSlot, scroll, midi]) e.hidden = !inst;
    const home = windowOf(layoutOf(s), "matrix") === "main";
    dock.textContent = home ? "Pop out" : "Dock";
    dock.title = home ? "Open the grid in a window of its own" : "Bring the grid back into the main window";
    if (!inst) { nameEl.textContent = "Matrix"; return; }
    const m = inst.matrix;
    nameEl.textContent = inst.name;
    summary.textContent = matrixSummary(m);
    matrixWarn(warn, m);
    if (!salvos || salvos.id !== inst.id) {
      salvos = {id: inst.id, ...salvoRow(inst)};
      salvoSlot.replaceChildren(salvos.el);
    }
    salvos.update(m);
    if (!filterSets || filterSets.id !== inst.id) {
      filterSets = {id: inst.id, ...filterSetRow(inst)};
      filterSlot.replaceChildren(filterSets.el);
    }
    filterSets.update(m, filterBox.checked);
    draw(inst, m);
  }
  function draw(inst, m) {
    latest = [inst, m];
    if (naming) return;
    const filtering = filterBox.checked;
    const now = JSON.stringify([inst.id, m, showAll.checked, filtering]);
    if (now === sig) return;
    sig = now;
    const addr = id => CFG.control.param.replace("{instance}", inst.id).replace("{param}", id);
    const view = (port, hidden) => api("/api/edit", {edits: [{op: "view", id: inst.id, port, hidden}]});
    function label(th, text, title, p) {
      th.append(text);
      th.title = title;
      if (p.hidden) th.classList.add("hidden");
      const b = el("button", {className: "small"});
      b.textContent = p.hidden ? "show" : "×";
      b.title = p.hidden ? "Show it in the grid again" : "Hide it from the grid (it keeps routing)";
      b.onclick = e => { e.stopPropagation(); view(p.id, !p.hidden); };
      th.append(b);
    }
    const inName = i => i.wired ? i.label : `input ${i.number}`;
    const outName = o => o.feeds.length ? `${o.label} → ${o.feeds.join(", ")}` : o.label;
    // Double-click an output's header to name it (#551): Enter keeps it, empty takes the name off,
    // Esc or clicking away keeps it as it was. A step of Undo; Bus router inputs it feeds follow.
    function rename(th, o) {
      const input = el("input", {type: "text", className: "rename", value: o.named ? o.label : "",
                                 placeholder: `Output ${o.number}`, maxLength: CFG.matrix.max_label});
      let closed = false;
      const close = () => { if (closed) return; closed = true; naming = false; sig = ""; draw(...latest); };
      input.onkeydown = e => {
        e.stopPropagation();
        if (e.key === "Enter") {
          const text = input.value.trim(); close();
          if (text !== (o.named ? o.label : ""))
            api("/api/edit", {edits: [{op: "label", id: inst.id, port: o.id, label: text || null}]});
        } else if (e.key === "Escape") close();
      };
      input.onblur = close;
      input.onclick = e => e.stopPropagation();
      naming = true;
      th.replaceChildren(input);
      input.focus(); input.select();
    }
    const lastIn = m.inputs.length - 1, lastOut = m.outputs.length - 1;
    const shownIn = m.inputs.map((i, k) => [i, k]).filter(([i]) => showAll.checked || !i.hidden);
    const shownOut = m.outputs.map((o, j) => [o, j]).filter(([o]) => showAll.checked || !o.hidden);
    const table = document.createElement("table");
    const head = table.createTHead().insertRow();
    head.append(el("th", {className: "corner", textContent: "in ↓ out →"}));
    shownOut.forEach(([o, j]) => {
      const th = document.createElement("th");
      label(th, o.label, `${outName(o)} (output ${o.number}): double-click to name it`, o);
      th.ondblclick = e => { if (!["BUTTON", "INPUT"].includes(e.target.tagName)) rename(th, o); };
      th.classList.toggle("unwired", !o.wired);
      th.classList.toggle("spare", j === lastOut && !o.wired);
      head.append(th);
    });
    const body = table.createTBody();
    shownIn.forEach(([i, k]) => {
      const tr = body.insertRow();
      const th = document.createElement("th");
      label(th, i.label, `${inName(i)} (input ${i.number})`, i);
      th.classList.toggle("unwired", !i.wired);
      th.classList.toggle("spare", k === lastIn && !i.wired);
      tr.append(th);
      shownOut.forEach(([o, j]) => {
        const td = tr.insertCell();
        const live = o.live === i.number, pending = o.pending === i.number, held = o.held === i.number;
        const state = held ? "held for Take" : pending ? "pending" : live && o.pending === null ? "live" : live ? "live, changing" : "free";
        const to = o.held ?? o.pending ?? o.live;        // where it is going: a click there clears it
        td.className = [live ? "live" : "", pending ? "pending" : "", held ? "held" : "", (!i.wired || !o.wired) ? "unwired" : "",
                        (k === lastIn && !i.wired) || (j === lastOut && !o.wired) ? "spare" : "",
                        i.hidden || o.hidden ? "hidden" : ""].filter(Boolean).join(" ");
        const loop = o.feedback.includes(i.number);
        if (loop) td.classList.add("loop");
        td.title = `${inName(i)} → ${outName(o)} (${state})` + (loop ? ": feeds back into itself, so it asks first" : "");
        if (filtering) {                    // a check box: is this Source on the output's panel?
          const checked = !o.filtered.includes(i.number);
          td.classList.toggle("checked", checked);
          td.classList.remove("loop");
          td.title = `${inName(i)} on ${o.label}: ${checked ? "offered (click to leave it out)" : "left out (click to offer it)"}`;
          td.onclick = () => send(CFG.control.filter.replace("{instance}", inst.id).replace("{output}", o.id), i.number, checked ? 0 : 1);
          return;
        }
        if (o.refused.includes(i.number) && to !== i.number) {       // the Matrix wouldn't take it (#941)
          td.classList.add("left-out");
          td.classList.remove("loop");
          td.title = `${o.label}'s Filter leaves ${inName(i)} out: check it with Filter on to route it here`;
          return;
        }
        td.onclick = () => {
          if (to === i.number) return send(addr(o.id), 0);
          const ask = () => menubar.dialog("Feedback", el("p", {textContent: `Route ${inName(i)} into ${outName(o)}? It feeds back into itself (one frame behind).`}),
                                           [["Route", () => send(addr(o.id), i.number, CFG.matrix.confirm)], ["Cancel", null]]);
          if (loop) return ask();
          send(addr(o.id), i.number).then(r => { if (r && r.ok === false) ask(); });    // it became one since this grid was drawn
        };
      });
    });
    scroll.replaceChildren(table);
    scroll.classList.toggle("filtering", filtering);
    fit();
    const ids = inst.id + ":" + m.outputs.map(o => o.id + "=" + o.label).join(",");
    if (ids !== midiSig) {                  // MIDI learn per output: a CC or pads switch it
      midiSig = ids;
      midi.replaceChildren("MIDI", ...m.outputs.map(o => midiLearn(addr(o.id), null, o.label)));
    }
  }
  function fit() {                          // cells as big as the pane allows (20 px to CFG.matrix.max_cell)
    const t = scroll.querySelector("table");
    if (!t || !scroll.clientWidth) return;
    const cols = Math.max(1, t.tHead.rows[0].cells.length - 1), rows = Math.max(1, t.tBodies[0].rows.length);
    const side = t.tBodies[0].rows.length ? t.tBodies[0].rows[0].cells[0].offsetWidth : 0;
    const w = (scroll.clientWidth - side - 2 * (cols + 2)) / cols;
    const h = (scroll.clientHeight - t.tHead.offsetHeight - 2 * (rows + 2)) / rows;
    const cell = Math.max(20, Math.min(CFG.matrix.max_cell, Math.floor(Math.min(w, h))));
    scroll.style.setProperty("--cell", cell + "px");
  }
  // for looking at it from the console or a driven browser: the Matrix it shows and its grid's size
  window.matrixReport = () => {
    const t = scroll && scroll.querySelector("table");
    return {matrix: mid, cell: t ? parseFloat(scroll.style.getPropertyValue("--cell")) : null,
            rows: t ? t.tBodies[0].rows.length : 0, cols: t ? t.tHead.rows[0].cells.length - 1 : 0};
  };
  return {update};
})();

