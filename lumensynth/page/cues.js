"use strict";
// The Cues pane (layout "cues"; View > Cues shows it): the patch's cue list (cues.py), played with
// Go. A cue names a Media, the Bus router it plays on where its Media reaches several, and what
// happens at its end. The host runs the list and says which cue is running, which is next and which
// Bus routers each Media reaches (state's "cues"); an edit here sends the whole list as it is to be.
const cuesPanel = (() => {
  let box = null, list, go, back, reset, now, add, msg, sig = "", rows = [], doc = {cues: []};
  const el = (tag, props) => Object.assign(document.createElement(tag), props || {});
  const fire = (word, ...args) => send(CFG.cues.address + word, ...args);
  const media = s => (s.instances || []).filter(i => i.media);
  const fileOf = i => { const p = i.params.find(p => p.id === i.names_file); return p && p.value ? String(p.value).replace(/"/g, "").split(/[\\/]/).pop() : ""; };
  const called = (s, id) => ((s.instances || []).find(i => i.id === id) || {name: id}).name;
  const nameOf = (s, c) => c.name || (c.media ? called(s, c.media) : "A newer version's cue");
  const reached = id => (doc.routers || {})[id] || [];      // the Bus routers a Media reaches
  const time = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  async function set(change) {
    const cues = doc.cues.map(({problem, ...c}) => c);
    change(cues);
    doc = {...doc, cues};                   // an edit right behind this one starts from it, not the last poll's list
    const r = await api("/api/edit", {edits: [{op: CFG.cues.op, cues}]});
    msg.textContent = r.ok === false ? r.error : "";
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
  function build() {
    box = el("div", {className: "box", id: "cues"});
    const bar = el("div", {className: "cue-bar"});
    go = el("button", {className: "cue-go", textContent: CFG.cues.triggers.go, title: "Start the next cue, at once"});
    back = el("button", {className: "cue-back", textContent: CFG.cues.triggers.back, title: "Start the cue before, from its beginning"});
    reset = el("button", {className: "small", textContent: CFG.cues.triggers.reset, title: "The next Go starts the first cue. What is on screen stays"});
    go.onclick = () => fire("go");
    back.onclick = () => fire("back");
    reset.onclick = () => fire("reset");
    now = el("div", {className: "cue-now"});
    bar.append(go, midiLearn(CFG.cues.address + "go"), back, midiLearn(CFG.cues.address + "back"), now, reset);
    list = el("div");
    add = el("button", {textContent: "Add cue", title: "A cue at the end of the list, for the first Media that has none"});
    add.onclick = () => set(cues => {
      const all = media(STATE), free = all.find(i => !cues.some(c => c.media === i.id)) || all[0];
      if (free) cues.push({media: free.id, end: cues.length ? "loop" : "next"});
    });
    msg = el("div", {className: "msg"});
    box.append(el("h2", {textContent: "Cues"}), bar, list, el("div", {className: "presets"}), msg);
    box.querySelector(".presets").append(add);
    $("parked").append(box);                // a pane: tiles places it
  }
  function rebuild(s) {
    rows = [];
    list.replaceChildren();
    doc.cues.forEach((c, i) => {
      const row = el("div", {className: "cue-row"});
      const start = el("button", {textContent: `▶ ${i + 1}`, title: "Start this cue now"});
      start.onclick = () => fire("goto", i + 1);
      start.disabled = !c.media;            // kept for the version that made it (cues.py)
      const mark = el("span", {className: "mark"});
      const name = el("input", {type: "text", value: c.name || "", placeholder: nameOf(s, {...c, name: ""}), title: "The cue's name"});
      name.onchange = () => set(cues => { cues[i].name = name.value; });
      const which = el("select", {title: "The Media it plays"});
      for (const m of media(s)) which.append(new Option(m.name + (fileOf(m) ? ` (${fileOf(m)})` : ""), m.id, false, m.id === c.media));
      which.onchange = () => set(cues => {
        cues[i].media = which.value;
        if (!reached(which.value).includes(cues[i].router)) delete cues[i].router;      // picked for the Media before
      });
      const routers = reached(c.media), on = el("select", {className: "router", title: "The Bus router it plays on. Starting the cue cuts that one and no other"});
      if (!c.router) on.append(new Option("Pick a Bus router", "", true, true));
      for (const id of routers) on.append(new Option(called(s, id), id, false, id === c.router));
      if (c.router && !routers.includes(c.router)) on.append(new Option(`${called(s, c.router)} (not wired)`, c.router, true, true));
      on.onchange = () => set(cues => { cues[i].router = on.value; });
      const choice = routers.length > 1 || (c.router && !routers.includes(c.router));
      const end = el("select", {className: "end", title: "What happens at the end of the clip"});
      const ends = CFG.cues.ends;
      for (const [id, label] of Object.entries(c.end in ends ? ends : {...ends, [c.end]: `${ends.hold} (${c.end})`})) end.append(new Option(label, id, false, id === c.end));
      end.onchange = () => set(cues => { cues[i].end = end.value; });
      const move = (text, to, title) => {
        const b = el("button", {className: "small", textContent: text, title, disabled: to < 0 || to >= doc.cues.length});
        b.onclick = () => set(cues => { cues.splice(to, 0, cues.splice(i, 1)[0]); });
        return b;
      };
      const gone = el("button", {className: "small", textContent: "×", title: "Remove this cue (Undo brings it back)"});
      gone.onclick = () => set(cues => { cues.splice(i, 1); });
      const problem = el("div", {className: "problem"});
      const learn = cueLearn(c);
      row.append(start, mark, name, ...(c.media ? [which, ...(choice ? [on] : []), end, learn] : []), move("↑", i - 1, "Move up"), move("↓", i + 1, "Move down"), gone, problem);
      list.append(row);
      rows.push({row, mark, problem, learn});
    });
    if (!rows.length) list.append(el("div", {className: "module", textContent: media(s).length
      ? "Add a cue for each clip. Wire each Media to an input of one Bus router, and its Program to your Output"
      : "A cue plays a Media: add one to the node graph for each clip, each wired to an input of one Bus router"}));
  }
  function update(s) {
    if (!box) build();
    doc = s.cues || {cues: []};
    const want = JSON.stringify([doc.cues.map(({problem, ...c}) => c), media(s).map(i => [i.id, i.name, fileOf(i), reached(i.id).map(id => [id, called(s, id)])])]);
    if (want !== sig && !(list.contains(document.activeElement) && document.activeElement.type === "text")) { sig = want; rebuild(s); }
    const at = doc.current - 1, next = doc.next - 1, running = doc.cues[at], following = doc.cues[next];
    rows.forEach((r, i) => {
      r.row.classList.toggle("current", i === at);
      r.row.classList.toggle("next", i === next);
      setText(r.mark, i === at ? "RUNNING" : i === next ? "NEXT" : "");
      r.learn.update(s.midi || {});
      setText(r.problem, (doc.cues[i] || {}).problem || "");
    });
    go.disabled = !following;
    back.disabled = !(at > 0);
    reset.disabled = !running;
    add.disabled = !media(s).length;
    const said = (running ? `${at + 1} ${nameOf(s, running)}` : "Nothing running") + (following ? ` · next: ${next + 1} ${nameOf(s, following)}` : running ? " · last cue" : "");
    const left = running && doc.remaining != null ? time(doc.remaining) : "";
    if (now.said !== said + left) {
      now.said = said + left;
      now.replaceChildren(...(left ? [el("span", {className: "left", textContent: left}), " "] : []), said);
    }
  }
  return {update};
})();
