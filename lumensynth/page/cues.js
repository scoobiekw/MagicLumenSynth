"use strict";
// The Cues pane (layout "cues"; View > Cues shows it): the patch's cue lists (cues.py), one under the
// other. The Master list is on top with a large Go; each other list has a Launch, Go, Back and Reset of
// its own, and every list folds down to its buttons and what it is on. A cue names a Media, the Bus
// router it plays on where its Media reaches several, and what happens at its end. The host runs the
// lists and says which cue of each is running, which is next and which Bus routers each Media reaches
// (state's "cues"); an edit here sends all the lists as they are to be.
const cuesPanel = (() => {
  const FOLDED = "lumensynth.cues.folded";      // the ids of the lists folded on this computer
  const NONE = {lists: [], runs: {}, problems: {}, routers: {}};
  let box = null, place, main, addList, msg, sig = "", sections = [], doc = NONE, sending = 0, last = Promise.resolve();
  const folded = new Set(JSON.parse(localStorage.getItem(FOLDED) || "[]"));
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const fire = (word, ...args) => send(CFG.cues.address + word, ...args);
  const addressOf = (x, word) => CFG.cues.list.replace("{list}", x.id).replace("{word}", word);
  const media = s => (s.instances || []).filter(i => i.media);
  const fileOf = i => { const p = i.params.find(p => p.id === i.names_file); return p && p.value ? String(p.value).replace(/"/g, "").split(/[\\/]/).pop() : ""; };
  const called = (s, id) => ((s.instances || []).find(i => i.id === id) || {name: id}).name;
  const nameOf = (s, c) => c.name || (c.media ? called(s, c.media) : "A newer version's cue");
  const reached = id => doc.routers[id] || [];      // the Bus routers a Media reaches
  const time = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  async function edit(change, op = lists => ({op: CFG.cues.op, lists})) {
    const lists = doc.lists.map(x => ({...x, cues: x.cues.map(c => ({...c}))}));
    change(lists);
    doc = {...doc, lists};                  // an edit right behind this one starts from it, not the last poll's lists
    sending++;                              // one after another: a name just typed lands before the button pressed next
    const sent = last = last.then(() => api("/api/edit", {edits: [op(lists)]})).catch(e => ({ok: false, error: String(e)}));
    const r = await sent;
    sending--;
    msg.textContent = r.ok === false ? r.error : "";
  }
  // (By id, not by place: a row may be a moment behind the lists.)
  const editList = (x, change) => edit(lists => { const at = lists.findIndex(y => y.id === x.id); if (at >= 0) change(lists, at); });
  const editCue = (x, c, change) => editList(x, (lists, n) => {
    const cues = lists[n].cues, at = cues.findIndex(d => d.id === c.id);
    if (at >= 0) change(cues, at);
  });
  function makeMaster(x) {
    edit(lists => { const at = lists.findIndex(y => y.id === x.id); if (at > 0) lists.unshift(lists.splice(at, 1)[0]); },
         () => ({op: CFG.cues.make_master, id: x.id}));
  }
  // A cue's own MIDI button: it learns the cue's id, not its place, so the list can be put in another order.
  function cueLearn(c) {
    const addr = CFG.cues.address + CFG.cues.start, args = [c.id];
    const wrap = el("span", {className: "midi"}), learn = el("button", {className: "small"});
    const clear = el("button", {className: "small", textContent: "×", title: "Clear this cue's mappings"});
    const mine = a => JSON.stringify(a || []) === JSON.stringify(args);
    learn.onclick = () => api("/api/midi/learn", learn.classList.contains("learning") ? {address: null} : {address: addr, args});
    clear.onclick = () => api("/api/midi/clear", {address: addr, args});
    wrap.append(learn, clear);
    wrap.update = midi => {
      const learning = midi.learning === addr && mine(midi.learning_args), all = (midi.mappings || []).filter(m => m.target === addr && mine(m.args));
      learn.classList.toggle("learning", learning);
      setText(learn, learning ? "…" : all.length ? all.map(controlName).join(" · ") : "MIDI");
      learn.title = learning ? "Press a note or button on your MIDI controller (click or Esc to stop)" : "MIDI learn: a note or button that starts this cue";
      clear.hidden = !all.length;
    };
    return wrap;
  }
  // What a list is worked by, and what it is on. The Master list's (no `x`) is built once: a press on its
  // Go never falls between two of them.
  function controls(x) {
    const bar = el("div", {className: "cue-bar"}), now = el("div", {className: "cue-now"});
    const button = (word, className, title) => {
      const b = el("button", {className, textContent: CFG.cues.triggers[word], title});
      b.onclick = () => x ? send(addressOf(x, word)) : fire(word);
      return b;
    };
    const launch = x && button(CFG.cues.launch, "cue-launch", "Start this list at its first cue. The Master list stays where it is");
    const go = button("go", "cue-go", "Start the next cue, at once"), back = button("back", "cue-back", "Start the cue before, from its beginning");
    const reset = button("reset", "small", "The next Go starts the first cue. What is on screen stays");
    bar.append(...(x ? [launch, go, back] : [go, midiLearn(CFG.cues.address + "go"), back, midiLearn(CFG.cues.address + "back")]), now, reset);
    bar.update = (s, cues, run) => {
      const at = run.current - 1, next = run.next - 1, running = cues[at], following = cues[next];
      if (launch) launch.disabled = !cues.some(c => c.media);
      go.disabled = !following;
      back.disabled = !cues.some((c, i) => i < at && c.media);
      reset.disabled = !running;
      const said = (running ? `${at + 1} ${nameOf(s, running)}` : "Nothing running") + (following ? ` · next: ${next + 1} ${nameOf(s, following)}` : running ? " · last cue" : "");
      const left = running && run.remaining != null ? time(run.remaining) : "";
      if (now.said === said + left) return;
      now.said = said + left;
      now.replaceChildren(...(left ? [el("span", {className: "left", textContent: left}), " "] : []), said);
    };
    return bar;
  }
  function build() {
    box = el("div", {className: "box", id: "cues"});
    main = controls(null);
    place = el("div");
    addList = el("button", {textContent: "Add list", title: "A cue list of its own, launched by itself beside the Master list"});
    addList.onclick = () => edit(lists => { lists.push({cues: []}); });
    msg = el("div", {className: "msg"});
    const row = el("div", {className: "presets"});
    row.append(addList);
    box.append(el("h2", {textContent: "Cues"}), place, row, msg);
    $("parked").append(box);                // a pane: tiles places it
  }
  function cueRow(s, x, c, i) {
    const row = el("div", {className: "cue-row"}), change = f => editCue(x, c, f);
    const start = el("button", {textContent: `▶ ${i + 1}`, title: "Start this cue now"});
    start.onclick = () => fire(CFG.cues.start, c.id);
    start.disabled = !c.media;              // kept for the version that made it (cues.py)
    const mark = el("span", {className: "mark"});
    const name = el("input", {type: "text", value: c.name || "", placeholder: nameOf(s, {...c, name: ""}), title: "The cue's name"});
    name.onchange = () => change((cues, at) => { cues[at].name = name.value; });
    const which = el("select", {title: "The Media it plays"});
    for (const m of media(s)) which.append(new Option(m.name + (fileOf(m) ? ` (${fileOf(m)})` : ""), m.id, false, m.id === c.media));
    which.onchange = () => change((cues, at) => {
      cues[at].media = which.value;
      if (!reached(which.value).includes(cues[at].router)) delete cues[at].router;      // picked for the Media before
    });
    const routers = reached(c.media), on = el("select", {className: "router", title: "The Bus router it plays on. Starting the cue cuts that one and no other"});
    if (!c.router) on.append(new Option("Pick a Bus router", "", true, true));
    for (const id of routers) on.append(new Option(called(s, id), id, false, id === c.router));
    if (c.router && !routers.includes(c.router)) on.append(new Option(`${called(s, c.router)} (not wired)`, c.router, true, true));
    on.onchange = () => change((cues, at) => { cues[at].router = on.value; });
    const choice = routers.length > 1 || (c.router && !routers.includes(c.router));
    const end = el("select", {className: "end", title: "What happens at the end of the clip"});
    const ends = CFG.cues.ends;
    for (const [id, label] of Object.entries(c.end in ends ? ends : {...ends, [c.end]: `${ends.hold} (${c.end})`})) end.append(new Option(label, id, false, id === c.end));
    end.onchange = () => change((cues, at) => { cues[at].end = end.value; });
    const move = (text, by, title) => {
      const b = el("button", {className: "small", textContent: text, title, disabled: i + by < 0 || i + by >= x.cues.length});
      b.onclick = () => change((cues, at) => { cues.splice(at + by, 0, cues.splice(at, 1)[0]); });
      return b;
    };
    const gone = el("button", {className: "small", textContent: "×", title: "Remove this cue (Undo brings it back)"});
    gone.onclick = () => change((cues, at) => { cues.splice(at, 1); });
    const problem = el("div", {className: "problem"});
    const learn = cueLearn(c);
    row.append(start, mark, name, ...(c.media ? [which, ...(choice ? [on] : []), end, learn] : []), move("↑", -1, "Move up"), move("↓", 1, "Move down"), gone, problem);
    row.update = (s, run) => {
      const running = i === run.current - 1, next = i === run.next - 1;
      row.classList.toggle("current", running);
      row.classList.toggle("next", next);
      setText(mark, running ? "RUNNING" : next ? "NEXT" : "");
      learn.update(s.midi || {});
      setText(problem, doc.problems[c.id] || "");
    };
    return row;
  }
  // One list: its name and what changes it as a whole, its buttons, its cues. `n`: 0 the Master list.
  function section(s, x, n) {
    const part = el("div", {className: "cue-list"}), head = el("div", {className: "cue-head"}), body = el("div", {className: "cue-body"});
    part.classList.toggle("master", !n);
    const fold = el("button", {className: "small cue-fold"});
    const showFold = () => {
      const shut = folded.has(x.id);
      part.classList.toggle("folded", shut);
      setText(fold, shut ? "▸" : "▾");
      fold.title = shut ? "Show this list's cues" : "Fold this list down to its buttons";
      fold.setAttribute("aria-expanded", String(!shut));
    };
    fold.onclick = () => {
      folded.has(x.id) ? folded.delete(x.id) : folded.add(x.id);
      localStorage.setItem(FOLDED, JSON.stringify([...folded]));
      showFold();
    };
    const name = el("input", {type: "text", value: x.name || "", placeholder: n ? `Cue list ${x.id}` : "Master list",
                              title: `The list's name. Its OSC addresses, ${addressOf(x, CFG.cues.launch)} and so on, stay as they are when it changes`});
    name.onchange = () => editList(x, (lists, at) => { lists[at].name = name.value; });
    head.append(fold, name);
    if (n) {
      const move = (text, by, title, disabled) => {
        const b = el("button", {className: "small", textContent: text, title, disabled});
        b.onclick = () => editList(x, (lists, at) => { if (at + by > 0) lists.splice(at + by, 0, lists.splice(at, 1)[0]); });
        return b;
      };
      const master = el("button", {className: "small", textContent: "Make master", title: "Put this list on top: the large Go and Back then run it"});
      master.onclick = () => makeMaster(x);
      const gone = el("button", {className: "small", textContent: "×", title: "Remove this list and its cues (Undo brings it back)"});
      gone.onclick = () => editList(x, (lists, at) => { lists.splice(at, 1); });
      const tools = el("span", {className: "cue-tools"});
      tools.append(master, move("↑", -1, "Move this list up, below the Master list", n < 2), move("↓", 1, "Move this list down", n > doc.lists.length - 2), gone);
      head.append(tools);
    } else if (x.name) {                    // (without a name it says so in its place)
      head.append(el("span", {className: "cue-is", textContent: "MASTER", title: "The list the large Go and Back run. Make master, on another list, puts that one here"}));
    }
    const bar = n ? controls(x) : main, rows = x.cues.map((c, i) => cueRow(s, x, c, i));
    const add = el("button", {textContent: "Add cue", title: "A cue at the end of this list, for the first Media that has none"});
    add.onclick = () => editList(x, (lists, at) => {
      const all = media(STATE), cues = lists[at].cues, free = all.find(i => !lists.some(y => y.cues.some(c => c.media === i.id))) || all[0];
      if (free) cues.push({media: free.id, end: cues.length ? "loop" : "next"});
    });
    const foot = el("div", {className: "presets"});
    foot.append(add);
    if (!rows.length) body.append(el("div", {className: "module", textContent: !media(s).length
      ? "A cue plays a Media: add one to the node graph for each clip, each wired to an input of one Bus router"
      : n ? "No cues yet" : "Add a cue for each clip. Wire each Media to an input of one Bus router, and its Program to your Output"}));
    body.append(...rows, foot);
    part.append(head, bar, body);
    showFold();
    part.update = s => {
      const run = doc.runs[x.id] || {current: 0, next: 0, remaining: null};
      bar.update(s, x.cues, run);
      for (const row of rows) row.update(s, run);
      add.disabled = !media(s).length;
    };
    return part;
  }
  function update(s) {
    if (!box) build();
    doc = {...(s.cues || NONE), ...(sending ? {lists: doc.lists} : {})};     // (not back to a poll from before an edit)
    if (sending) return;
    const want = JSON.stringify([doc.lists, media(s).map(i => [i.id, i.name, fileOf(i), reached(i.id).map(id => [id, called(s, id)])])]);
    if (want !== sig && !(place.contains(document.activeElement) && document.activeElement.type === "text")) {
      sig = want;
      sections = doc.lists.map((x, n) => section(s, x, n));
      place.replaceChildren(...sections);
    }
    for (const part of sections) part.update(s);
  }
  return {update};
})();
