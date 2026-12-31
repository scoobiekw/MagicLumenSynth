// ---------------------------------------------------------------- instance panels
// Double-click a panel's name to rename the instance, as in the node graph: Enter keeps the name,
// Esc or clicking away doesn't, and its id (its OSC address) stays.
function renamePanel(title, id) {
  if (title.hidden) return;
  const input = Object.assign(document.createElement("input"),
    {type: "text", className: "rename", value: title.textContent, title: `Its id, ${id}, stays its OSC address`});
  let closed = false;              // once only: removing the focused input fires its blur, which closes too
  const close = () => { if (closed) return; closed = true; input.remove(); title.hidden = false; };
  input.onkeydown = e => {
    e.stopPropagation();
    if (e.key === "Enter") {
      const name = input.value.trim(); close();
      if (name && name !== title.textContent) api("/api/edit", {edits: [{op: "rename", id, name}]});
    } else if (e.key === "Escape") close();
  };
  input.onblur = close;
  title.hidden = true; title.after(input);
  input.focus(); input.select();
}
// A box's short label (#581, short_labels.py), under its name: what TouchOSC shows of the name where
// room is tight. Until edited it is the name shortened (dim); Enter or clicking away keeps an edit,
// emptied it goes back to the name shortened, Esc puts it back. A step of Undo. [input, update(o)]:
// o is the instance's (or Group's) entry, with its short_label and short_label_own.
function shortLabelField(id) {
  const input = Object.assign(document.createElement("input"), {type: "text", className: "short-label",
    maxLength: CFG.short_label.most, title: "Short label: what TouchOSC shows of the name where room is tight"
      + " (emptied: the name shortened)"});
  let shown = null;
  input.onkeydown = e => {
    e.stopPropagation();
    if (e.key === "Enter") input.blur();
    else if (e.key === "Escape") { input.value = shown ? shown.short_label : ""; input.blur(); }
  };
  input.onblur = () => {
    const text = input.value.trim();
    if (!shown || text === shown.short_label) return;
    if (!text && !shown.short_label_own) { input.value = shown.short_label; return; }    // nothing to clear
    api("/api/edit", {edits: [{op: "short_label", id, short_label: text}]});
  };
  const update = o => {
    shown = o;
    input.classList.toggle("own", !!o.short_label_own);
    if (document.activeElement !== input) input.value = o.short_label || "";
  };
  return [input, update];
}
// Before a Full Screen covers the display the app's own window is on: "are you sure?", naming
// the way out (Ctrl+Shift+D). True to go ahead.
async function coverOk(display) {
  const r = await api("/api/full_screen/check", {display});
  return !r.ui || confirm(`${r.name} is the display MagicLumenSynth's window is on: Full Screen will cover it.\n\n`
                          + "Ctrl+Shift+D switches Full Screen off again.\n\nCover it?");
}
// A pick (select.pick) beside a text field: a blank first entry, then `options`.
// A text field's suggestions (its datalist) and the pick beside it, `kind` ("sources", "fonts",
// "displays", "outputs") of instance iid, every copy: a Group panel's Control of the parameter has
// its own with the same ids, and the card's may not be built (cards, #580). key: what options()
// gives, so an unchanged list isn't written again.
function fillLists(kind, iid, key, options) {
  const lists = document.querySelectorAll(`datalist[id="${CSS.escape(`${kind}-${iid}`)}"], select[id="${CSS.escape(`pick-${kind}-${iid}`)}"]`);
  for (const el of lists) {
    if (el.dataset.names === key) continue;
    el.dataset.names = key;
    el.replaceChildren(...(el.tagName === "SELECT" ? [new Option("", "")] : []), ...options());
  }
}

const shownBy = (inst, s) =>                       // a parameter's shown_by holds: a toggle on, or a choice one of some
  typeof s === "string" ? !!liveValue(inst, s) : s.in.includes(liveValue(inst, s.parameter));
const liveValue = (inst, id) => {                   // an instance's parameter as the page last saw it
  const now = STATE && STATE.instances.find(i => i.id === inst.id);
  const p = (now || inst).params.find(p => p.id === id);
  return p && p.value;
};

function control(inst, p) {
  const addr = CFG.control.param.replace("{instance}", inst.id).replace("{param}", p.id);
  const row = document.createElement("div");
  row.className = "param";
  const label = document.createElement("span");
  label.className = "label"; label.textContent = p.name || p.id.replace(/_/g, " ");
  row.append(label);
  // Double-click its label, or the slider, list or checkbox itself, to set it back to its default
  // (a number or text box keeps double-click for selecting what's typed in it).
  // (a double-click leaves its control focused, and a focused control isn't moved by updates: blur it)
  const reset = p.type === "trigger" ? null : () => { document.activeElement.blur(); send(addr, p.type === "toggle" ? (p.default ? 1 : 0) : p.default); };
  label.title = reset ? `${addr}: double-click for the default, ${p.type === "choice" ? choiceLabel(String(p.default)) : fmt(p.default)}` : addr;
  if (p.tip) label.title = `${p.tip}\n${label.title}`;
  if (reset) label.ondblclick = reset;
  let update, rangePanel = null;
  if (p.type === "float") {
    const slider = Object.assign(document.createElement("input"), {type: "range", min: 0, max: 1000, step: 1});
    const box = Object.assign(document.createElement("input"), {type: "number", step: boxStep(p)});
    const unit = Object.assign(document.createElement("span"), {className: "unit", textContent: p.unit});
    slider.oninput = () => send(addr + "/norm", slider.value / 1000);
    slider.ondblclick = reset;
    // a PTZ camera's speed runs only while its slider is held, as on the controllers (one typed in stays)
    if (["ptz", "ndi_in"].includes(inst.module_id) && p.id.endsWith("_speed") && p.id !== "max_speed")
      slider.onchange = () => { slider.blur(); send(addr, 0); };
    box.onchange = () => { const v = parseFloat(box.value); if (Number.isFinite(v)) send(addr, v); };
    const val = document.createElement("span"); val.className = "val"; val.append(box, unit);
    row.append(slider, val);
    // Its Range in this patch (Min..Max, #284): the slider's full travel covers it. The instance's
    // Min/Max button shows these boxes; Reset goes back to the manifest's range.
    const panel = Object.assign(document.createElement("div"), {className: "rangepanel"});
    const step = p.whole ? 1 : "any";
    const [lo, hi] = ["Min", "Max"].map(name => {
      const input = Object.assign(document.createElement("input"), {type: "number", step});
      const l = document.createElement("label"); l.append(name, input); panel.append(l);
      return input;
    });
    const full = Object.assign(document.createElement("span"), {className: "unit"});
    const back = Object.assign(document.createElement("button"), {className: "small", textContent: "Reset",
      title: "Back to the module's own range"});
    panel.append(full, back);
    const sendRange = async () => {
      const a = parseFloat(lo.value), b = parseFloat(hi.value);
      // Min not below Max yet (raising both: Min typed first): wait for the other box
      for (const input of [lo, hi]) input.classList.toggle("bad", !(a < b));
      if (!(a < b)) return;
      const r = await send(addr + "/range", a, b);
      if (r && r.ok === false) menubar.dialog("Range", `Min and Max must be inside ${fmt(p.full_range[0])} .. ${fmt(p.full_range[1])}${p.whole ? ", whole numbers," : ""} and Min below Max`);
    };
    lo.onchange = hi.onchange = sendRange;
    back.onclick = () => { for (const input of [lo, hi]) input.classList.remove("bad"); send(addr + "/range"); };
    rangePanel = panel;                     // after the modulator's button and panel: see below
    // A rate's line under its slider: ÷2 and ×2 halve and double it, stopping at its range's ends
    // (the host's /halve and /double, learnable on MIDI); a rate per bar below 1 also reads as bars a turn
    let slow = null;
    if (p.rate) {
      const line = Object.assign(document.createElement("span"), {className: "rates"});
      for (const [suffix, text, what] of [["halve", "÷2", "Halve"], ["double", "×2", "Double"]]) {
        const b = Object.assign(document.createElement("button"), {className: "small", textContent: text,
          title: `${what} it: press again and again (it stops at the range's end)\n${addr}/${suffix}`});
        b.onclick = () => send(addr + "/" + suffix);
        line.append(b);
      }
      slow = p.per_bar ? Object.assign(document.createElement("span"), {className: "unit slow"}) : null;
      line.append(...(slow ? [slow] : []), midiLearn(addr + "/halve", null, "MIDI ÷2"), midiLearn(addr + "/double", null, "MIDI ×2"));
      row.append(line);
    }
    let rangesShown = "";                 // the Range the row last showed: a big patch has ~1000 of these rows
    update = q => { if (document.activeElement !== slider) slider.value = Math.round(q.norm * 1000);
                    if (document.activeElement !== box) box.value = fmt(q.value);
                    if (slow) { const t = slowRate(q.value, p.unit); if (slow.textContent !== t) slow.textContent = t; }
                    const [a, b] = q.range || p.range, [fa, fb] = q.full_range || p.range;
                    p.range = [a, b];               // the modulator's Window reads it
                    const ranges = `${a} ${b} ${fa} ${fb}`;
                    const typing = [lo, hi].includes(document.activeElement) || lo.classList.contains("bad");
                    const boxesRight = lo.value === fmt(a) && hi.value === fmt(b);   // a refused pair puts them back
                    if (ranges === rangesShown && !typing && boxesRight) return;   // unchanged: no writes, so no relayout
                    rangesShown = typing ? "" : ranges;    // a box being typed in is set once it's left
                    const narrowed = a !== fa || b !== fb;
                    slider.classList.toggle("narrowed", narrowed);
                    slider.title = `${fmt(a)} .. ${fmt(b)} ${p.unit || ""}` + (narrowed ? ` (its Range in this patch; the module's is ${fmt(fa)} .. ${fmt(fb)})` : "");
                    if (!lo.classList.contains("bad"))       // not while a pair is half typed
                      for (const [input, v] of [[lo, a], [hi, b]]) if (document.activeElement !== input) input.value = fmt(v);
                    for (const input of [lo, hi]) { input.min = fa; input.max = fb; }
                    full.textContent = `${p.unit || ""} of ${fmt(fa)} .. ${fmt(fb)}`;
                    back.disabled = !narrowed; };
  } else if (p.type === "choice") {
    const sel = document.createElement("select");
    const retired = p.retired_choices || [];        // kept working for old patches, not offered
    for (const c of p.choices) if (!retired.includes(c)) sel.append(new Option(choiceLabel(c), c));
    sel.onchange = () => send(addr, sel.value);
    sel.ondblclick = reset;
    const note = document.createElement("span");      // a history's precision: the memory it takes
    row.append(sel, note);
    update = q => { for (const o of [...sel.options])          // a retired choice: listed only while selected
                      if (retired.includes(o.value) && o.value !== q.value) o.remove();
                    if (retired.includes(q.value) && ![...sel.options].some(o => o.value === q.value))
                      sel.append(new Option(choiceLabel(q.value), q.value));
                    if (document.activeElement !== sel) sel.value = q.value;
                    note.textContent = q.memory || ""; };
  } else if (p.type === "toggle") {
    const cb = Object.assign(document.createElement("input"), {type: "checkbox"});
    cb.onchange = async () => {
      if (inst.full_screen && p.id === "on" && cb.checked && !(await coverOk(liveValue(inst, "display")))) {
        cb.checked = false;
        return;
      }
      send(addr, cb.checked ? 1 : 0);
    };
    cb.ondblclick = reset;
    row.append(cb, document.createElement("span"));
    update = q => { cb.checked = !!q.value; };
  } else if (p.type === "trigger") {
    const b = Object.assign(document.createElement("button"), {textContent: p.id === "take" ? "Take" : "Fire"});
    b.title = "Fires " + (CFG.choice_labels[p.quantize] || "at the point its " + p.quantize.replace(/_/g, " ") + " picks");
    b.dataset.trigger = p.id; b.dataset.label = b.textContent; b.dataset.quantize = p.quantize;
    if (p.fade) autoButton(b, p.fade);
    b.onclick = () => { if (p.id === "take" && isBusRouter(inst)) lastBusRouter = inst.id; send(addr, 1); };
    row.append(b, document.createElement("span"));
    update = () => {};
  } else if (p.type === "color") {
    const c = Object.assign(document.createElement("input"), {type: "color"});
    c.oninput = () => send(addr, c.value);
    row.append(c, document.createElement("span"));
    update = q => { if (document.activeElement !== c) c.value = q.value; };
  } else {
    // A multiline text (manifest "multiline") is a text box, 2 to 6 rows with its lines, then it scrolls
    const t = p.multiline ? document.createElement("textarea")
                          : Object.assign(document.createElement("input"), {type: "text"});
    const fit = () => {
      const rows = Math.min(6, Math.max(2, t.value.split("\n").length));
      if (p.multiline && t.rows !== rows) t.rows = rows;
    };
    let applied = null;        // what the text box last sent or was shown
    // A source module's sources found, a Full Screen's displays connected, or a Viewer's Outputs to
    // follow (#401): a datalist suggests them while typing (it shows only those matching what the
    // field holds), and the pick beside it always lists them all; picking one sets the field as
    // typing it would.
    // A Countdown's font: the installed fonts (STATE.fonts, fonts.py), the same way.
    const offer = p.id === inst.names_source ? "sources" : p.id === inst.names_display ? "displays"
                : p.id === inst.names_output ? "outputs" : p.id === inst.names_font ? "fonts" : null;
    let pick = null;
    if (offer) {
      const list = Object.assign(document.createElement("datalist"), {id: `${offer}-${inst.id}`});
      t.setAttribute("list", list.id);
      t.title = offer === "sources" ? (inst.any_source === "settings" ? `"settings" takes the device chosen in the Audio settings`
                                       : `"any" takes the first ${inst.receives_over} source found; part of a name finds it too`)
              : offer === "outputs" ? "The Output to follow (its id), when Follows is an Output: the Viewer shows what is wired into it"
              : offer === "fonts" ? "An installed font by name; Default is the app's own"
              : "The display to fill: its name, or its number in the list";
      pick = Object.assign(document.createElement("select"),
                                 {id: `pick-${offer}-${inst.id}`, className: "pick",
                                  title: `Every ${offer === "sources" ? "source found" : offer === "outputs" ? "Output in the patch"
                                                  : offer === "fonts" ? "font installed" : "display connected"}`});
      pick.onchange = () => {
        if (!pick.value) return;
        t.value = pick.value;
        pick.selectedIndex = 0;
        t.onchange();
      };
      row.append(list);
    }
    t.onchange = async () => {
      if (p.multiline && t.value === applied) return;      // sent by Enter already: leaving doesn't again
      applied = t.value;
      if (p.id === inst.names_display && liveValue(inst, "on") && !(await coverOk(t.value))) {
        t.value = liveValue(inst, p.id);          // not chosen: back to the display it had
        return;
      }
      send(addr, t.value);
    };
    if (p.multiline) {          // Shift+Enter is a new line; Enter alone applies, as leaving the box does
      t.title = "Shift+Enter starts a new line; Enter applies";
      t.oninput = fit;
      t.onkeydown = e => {
        if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;     // composing: the IME's Enter
        e.preventDefault();
        t.onchange();
      };
    }
    // A Media's files: Browse and Folder open the app window's dialogs (a browser has none: type it)
    const browse = p.id === inst.names_file || p.id === inst.names_then ? [false, true].map(folder => {
      const b = Object.assign(document.createElement("button"), {className: "small", textContent: folder ? "Folder…" : "Browse…",
        title: folder ? "A folder of numbered images: an image sequence" : "A video, audio or image file"});
      b.onclick = async () => {
        const path = window.pywebview && window.pywebview.api && await window.pywebview.api.pick_media(folder);
        if (!path) return;
        t.value = path;
        const r = await send(addr, path);
        if (r && r.ok === false) menubar.dialog("Media", r.error || `Can't use that path (at most ${255} characters)`);
      };
      return b;
    }) : [];
    // A Countdown's target: a date and time picker beside it sets it to the moment picked; it
    // shows the moment the target names now (new_year's, a time of day's), from the instance's report.
    const when = p.id === inst.names_time ? Object.assign(document.createElement("input"),
      {type: "datetime-local", step: 1, className: "pick", title: "Pick the date and time to count down to"}) : null;
    if (when) when.onchange = () => { if (when.value) { t.value = when.value.replace("T", " "); t.onchange(); } };
    // (a text box spans the row's last two columns: no empty cell after it)
    row.append(t, ...(pick ? [pick] : []), ...(when ? [when] : []), ...browse, ...(p.multiline ? [] : [document.createElement("span")]));
    update = q => {
      if (document.activeElement !== t) { t.value = q.value; applied = t.value; fit(); }
      if (when && document.activeElement !== when) {
        const now = STATE && STATE.instances.find(i => i.id === inst.id);
        const at = now && now.countdown && now.countdown.target;
        const seconds = v => v.length === 16 ? v + ":00" : v;   // a datetime-local drops :00 seconds
        if (at && seconds(when.value) !== at) when.value = at;
      }
      for (const b of browse) setHidden(b, !(window.pywebview && window.pywebview.api));
    };
  }
  const modUpdate = modulator(p, addr, row);
  if (rangePanel) row.append(rangePanel);
  return [row, q => { update(q); modUpdate(q); }];
}

// ---------------------------------------------------------------- modulators (LFOs, Followers)
// A "~" button on each parameter that can take one opens its modulator's settings. Source picks
// what it is: off, an LFO, or a Follower of one of the Measurements in STATE.measures (grouped by
// input, with their live values; a source no input offers now shows as missing). The track shows
// the base value (grey) and the value as modulated now (blue).
// Each poll sets only the ~ button. The panel is built when it is first opened (#580): a big patch
// has a modulatable row per float (1,500 in the Performance instrument), and their closed panels
// were 167,000 of the page's 238,000 elements, restyled with every change to the page. Before
// that, filling every closed panel each poll took half a second. It fills from the last state
// when it opens.
function modulator(p, addr, row) {
  if (!p.modulatable) return () => {};
  const btn = Object.assign(document.createElement("button"), {className: "small mod", textContent: "~", title: "Modulator (LFO or Follower)"});
  (row.querySelector(":scope > .val") || row.lastChild).append(btn);     // a float's value cell, not a rate's ÷2 ×2 line
  let shown = null, ui = null;           // the last parameter state; the panel, once built: {panel, fill}
  btn.onclick = () => {
    if (!ui) ui = modulatorPanel(p, addr, row);
    ui.panel.hidden = !ui.panel.hidden;
    if (!ui.panel.hidden && shown) ui.fill(shown);
  };
  return q => {
    shown = q;
    btn.classList.toggle("on", !!q.mod);
    if (ui && !ui.panel.hidden) ui.fill(q);
  };
}
// A modulator's panel, put in its row before the Range boxes (as it was when every row built one):
// {panel, fill(q)}.
function modulatorPanel(p, addr, row) {
  const M = CFG.modulators, mod = addr + "/mod/";
  const panel = document.createElement("div");
  panel.className = "modpanel"; panel.hidden = true;
  const field = (label, el) => { const l = document.createElement("label"); l.append(label, el); panel.append(l); return el; };
  const OFF = "\u0000off";              // Source's "Off": no Measurement can be called that
  const DMX = "\u0000dmx:";             // Source's "DMX <universe>: channel…": then Channel picks one
  const source = field("Source", document.createElement("select"));
  // A DMX channel's Measurement (dmx.measure_name): dmx/<protocol>/<universe>/<channel>[/fine].
  // /api/state lists the watched universes, not their 1023 Measurements each.
  const dmxName = (uni, ch, fine) => `dmx/${uni}/${ch}` + (fine ? "/fine" : "");
  const dmxParts = name => { const m = /^dmx\/(\w+\/\d+)\/(\d+)(\/fine)?$/.exec(name || ""); return m && {uni: m[1], ch: +m[2], fine: !!m[3]}; };
  const dmxChannel = Object.assign(document.createElement("input"), {type: "number", min: 1, max: 512, step: 1, value: 1});
  const dmxFine = Object.assign(document.createElement("input"), {type: "checkbox", title: "Read this channel and the next as one 16-bit value"});
  const dmxRow = document.createElement("label");
  dmxRow.append("Channel", dmxChannel, dmxFine, "fine");
  dmxRow.hidden = true;
  panel.append(dmxRow);
  let dmxUni = null;
  const sendDmx = () => {
    const ch = Math.min(512 - (dmxFine.checked ? 1 : 0), Math.max(1, Math.round(dmxChannel.valueAsNumber) || 1));
    if (dmxUni) send(mod + "source", dmxName(dmxUni, ch, dmxFine.checked));
  };
  dmxChannel.onchange = dmxFine.onchange = sendDmx;
  source.onchange = () => {
    if (source.value.startsWith(DMX)) { dmxUni = source.value.slice(DMX.length); dmxChannel.value = 1; dmxFine.checked = false; return sendDmx(); }
    send(...(source.value === OFF ? [mod + "shape", "off"] : [mod + "source", source.value]));
  };
  let sources = "";                      // what the Source list was built from
  const listSources = m => {
    const measures = (STATE && STATE.measures) || [], chosen = m ? (m.source || M.lfo) : OFF;
    const universes = (STATE && STATE.dmx && STATE.dmx.universes) || [];
    const sig = JSON.stringify([measures.map(x => x.name), chosen, universes]);
    if (sig !== sources) {
      sources = sig;
      source.replaceChildren(new Option("Off", OFF), new Option("LFO", M.lfo));
      const groups = new Map();
      for (const x of measures) {
        if (!groups.has(x.group)) groups.set(x.group, Object.assign(document.createElement("optgroup"), {label: x.group}));
        groups.get(x.group).append(new Option(x.label, x.name));
      }
      source.append(...groups.values());
      const dmx = dmxParts(m && m.source);
      if (universes.length || dmx) {
        const g = Object.assign(document.createElement("optgroup"), {label: "DMX"});
        for (const u of universes) g.append(new Option(`${u.group}: channel…`, DMX + `${u.protocol}/${u.universe}`));
        if (dmx) {
          const u = universes.find(u => `${u.protocol}/${u.universe}` === dmx.uni);
          g.append(new Option(`${u ? u.group : "DMX " + dmx.uni + " (not watched)"} ch ${dmx.ch}${dmx.fine ? " fine" : ""}`, m.source));
        }
        source.append(g);
      }
      if (m && m.source !== undefined && !dmx && !measures.some(x => x.name === m.source))
        source.append(new Option(m.source ? `${m.source} (missing)` : "(choose a Measurement)", m.source));
      source.value = chosen;
    }
    for (const o of source.querySelectorAll("optgroup option")) {      // live values
      const x = measures.find(x => x.name === o.value);
      if (x) o.textContent = `${x.label}  ${fmt(x.value)}`;
    }
    if (idle(source)) source.value = chosen;
  };
  const lfoOnly = [], followerOnly = [];
  const shape = field("Shape", document.createElement("select"));
  lfoOnly.push(shape.parentNode);
  // Shapes named for playing (#529): loop is the rising saw, bounce the triangle.
  for (const s of M.shapes) shape.append(new Option(M.shape_names[s] || s.replace(/_/g, " "), s));
  shape.onchange = () => send(mod + "shape", shape.value);
  const start = Object.assign(document.createElement("button"), {className: "small", textContent: "Start",
    title: "Start the once: one pass, then it holds (waits for the bar line under restart on the bar)"});
  start.onclick = () => send(mod + M.start);
  shape.parentNode.append(start);
  const sync = field("Sync", Object.assign(document.createElement("input"), {type: "checkbox"}));
  lfoOnly.push(sync.parentNode);
  sync.onchange = () => send(mod + "sync", sync.checked ? 1 : 0);
  const division = document.createElement("select");
  for (const d of M.divisions) division.append(new Option(d, d));
  division.onchange = () => send(mod + "rate", division.value);
  const hz = Object.assign(document.createElement("input"), {type: "number", step: "any", min: M.free_hz[0], max: M.free_hz[1]});
  hz.onchange = () => send(mod + "rate", parseFloat(hz.value));
  const rate = document.createElement("label"); rate.append("Rate", division, hz); panel.append(rate);
  const scale = field("Scale", Object.assign(document.createElement("input"), {type: "number", step: 0.05, min: M.scale[0], max: M.scale[1],
    title: "The period × this: tunes the rate between ÷2 and ×2"}));
  scale.onchange = () => send(mod + "scale", parseFloat(scale.value));
  const restart = field("Restart", document.createElement("select"));
  restart.title = "Restart on the bar: clock does as the Master clock's switch says; bar starts the cycle again on each bar line; free runs on at its speed";
  for (const r of M.restarts) restart.append(new Option(r, r));
  restart.onchange = () => send(mod + "restart", restart.value);
  lfoOnly.push(scale.parentNode, restart.parentNode);
  const phase = field("Phase", Object.assign(document.createElement("input"), {type: "number", step: 0.05, min: 0, max: 1}));
  lfoOnly.push(rate, phase.parentNode);
  phase.onchange = () => send(mod + "phase", parseFloat(phase.value));
  const number = (label, k, [min, max], step) => {
    const input = field(label, Object.assign(document.createElement("input"), {type: "number", step, min, max}));
    input.onchange = () => send(mod + k, parseFloat(input.value));
    followerOnly.push(input.parentNode);
    return input;
  };
  const gain = number("Gain", "gain", M.gain, 0.1);
  const attack = number("Attack s", "attack", M.follow_range, 0.01);
  const release = number("Release s", "release", M.follow_range, 0.01);
  const depth = field("Depth", Object.assign(document.createElement("input"), {type: "range", min: -1, max: 1, step: 0.01}));
  depth.oninput = () => send(mod + "depth", parseFloat(depth.value));
  for (const k of CFG.midi_learn.mod) {
    const learn = midiLearn(mod + k, null, "MIDI " + k);
    panel.append(learn);
    const lfo = M.lfo_settings.includes(k), follower = M.follower_settings.includes(k);
    if (lfo && !follower) lfoOnly.push(learn);              // depth is both's
    if (follower && !lfo) followerOnly.push(learn);
  }
  const now = Object.assign(document.createElement("span"), {className: "modnow"});
  panel.append(now);
  const track = document.createElement("div"); track.className = "modtrack";
  const base = Object.assign(document.createElement("span"), {className: "base"});
  const live = Object.assign(document.createElement("span"), {className: "live"});
  // Min..Max (modulators.py): the window, 0..1 along the parameter's curve, that the modulated
  // value is rescaled onto; a band on the track with a handle at each end to drag.
  const band = Object.assign(document.createElement("span"), {className: "window"});
  const [lo0, hi0] = M.window, WIN = {min: M.window_default.min, max: M.window_default.max};
  const win = {...WIN};
  let dragging = null, sentAt = 0;     // a state from before the last send can't move the handles back
  const readout = Object.assign(document.createElement("span"), {className: "modwindow"});
  const real = v => {                    // 0..1 along the curve -> the parameter's units
    if (p.type !== "float") return fmt(v);
    const [lo, hi] = p.range;
    return fmt(p.curve === "log" ? lo * (hi / lo) ** v : lo + v * (hi - lo));
  };
  const placeWindow = () => {
    const a = Math.min(win.min, win.max), b = Math.max(win.min, win.max);
    band.style.left = (a * 100) + "%"; band.style.width = ((b - a) * 100) + "%";
    handles[lo0].style.left = (win[lo0] * 100) + "%"; handles[hi0].style.left = (win[hi0] * 100) + "%";
    readout.textContent = `Min ${real(win.min)}  Max ${real(win.max)}`;
  };
  const handles = {};
  for (const k of [lo0, hi0]) {
    const h = handles[k] = Object.assign(document.createElement("span"), {className: "handle " + k,
      title: (k === lo0 ? "Min" : "Max") + ": drag to set the window the modulated value stays in; double-click resets"});
    h.onpointerdown = e => { dragging = k; h.setPointerCapture(e.pointerId); e.preventDefault(); };
    h.onpointermove = e => {
      if (dragging !== k) return;
      const r = track.getBoundingClientRect();
      win[k] = Math.round(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * 1000) / 1000;
      placeWindow();
      sentAt = performance.now();
      send(mod + k, win[k]);
    };
    h.onpointerup = h.onpointercancel = h.onlostpointercapture = () => { dragging = null; sentAt = performance.now(); };
    h.ondblclick = () => { win[k] = WIN[k]; placeWindow(); sentAt = performance.now(); send(mod + k, win[k]); };
  }
  track.append(band, base, live, handles[lo0], handles[hi0]);
  if (p.type !== "float") base.hidden = live.hidden = true;
  panel.append(readout, track);
  placeWindow();
  row.insertBefore(panel, row.querySelector(":scope > .rangepanel"));
  const idle = el => document.activeElement !== el;
  const fill = q => {
    const m = q.mod, follower = !!m && m.source !== undefined;
    listSources(m);
    const dmx = follower && dmxParts(m.source);
    dmxRow.hidden = !dmx;
    if (dmx) {
      dmxUni = dmx.uni;
      if (idle(dmxChannel)) dmxChannel.value = dmx.ch;
      if (idle(dmxFine)) dmxFine.checked = dmx.fine;
    }
    for (const e of lfoOnly) (e.built || e).hidden = !m || follower;        // built: a learn slot's button (#580)
    for (const e of followerOnly) (e.built || e).hidden = !follower;
    depth.parentNode.hidden = !m;
    track.hidden = readout.hidden = !m;
    if (!m) { now.textContent = ""; return; }
    if (!dragging && performance.now() - sentAt > 500 && m[lo0] !== undefined) {
      win[lo0] = m[lo0]; win[hi0] = m[hi0];
    }
    placeWindow();                         // its readout follows the parameter's Range too
    if (follower) {
      if (idle(gain)) gain.value = fmt(m.gain);
      if (idle(attack)) attack.value = fmt(m.attack);
      if (idle(release)) release.value = fmt(m.release);
    } else {
      if (idle(shape)) shape.value = m.shape;
      start.hidden = m.shape !== "once";
      if (idle(scale)) scale.value = fmt(m.scale);
      if (idle(restart)) restart.value = m.restart;
      if (idle(sync)) sync.checked = m.sync;
      division.hidden = !m.sync; hz.hidden = m.sync;
      if (m.sync && idle(division)) division.value = m.rate;
      if (!m.sync && idle(hz)) hz.value = fmt(m.rate);
      if (idle(phase)) phase.value = m.phase;
    }
    if (idle(depth)) depth.value = m.depth;
    now.textContent = "now " + (typeof q.live === "boolean" ? (q.live ? "on" : "off") : fmt(q.live));
    if (q.live_norm !== undefined) {
      base.style.left = (q.norm * 100) + "%";
      live.style.left = (Math.min(Math.max(q.live_norm, 0), 1) * 100) + "%";
    }
  };
  return {panel, fill};
}

// ---------------------------------------------------------------- presets
// A row for an instance's Presets: recall one of its module's, or save its values as one.
function presetRow(inst) {
  const fill = key => CFG.control[key].replace("{instance}", inst.id);
  const row = Object.assign(document.createElement("div"), {className: "presets"});
  const label = Object.assign(document.createElement("span"), {className: "unit", textContent: "Preset"});
  const pick = document.createElement("select");
  pick.title = "This module's Presets";
  const recall = Object.assign(document.createElement("button"), {textContent: "Recall"});
  recall.onclick = () => { if (pick.value) send(fill("preset_recall"), pick.value); };
  const name = Object.assign(document.createElement("input"), {type: "text", placeholder: "name"});
  const save = Object.assign(document.createElement("button"), {textContent: "Save", title: "Save these values as a Preset (replaces one of that name)"});
  save.onclick = async () => {
    const n = name.value.trim();
    if (!n) return name.focus();
    const r = await send(fill("preset_save"), n);
    if (r.ok) { name.value = ""; pick.dataset.want = n; }
  };
  name.onkeydown = e => { if (e.key === "Enter") save.onclick(); };
  row.append(label, pick, recall, name, save);
  let shown = null;
  const update = names => {
    const sig = names.join("\n");
    if (sig === shown) return;
    shown = sig;
    const keep = pick.dataset.want || pick.value;
    pick.textContent = "";
    for (const n of names) pick.append(new Option(n, n));
    const match = names.find(n => n.toLowerCase() === keep.toLowerCase());
    if (match) pick.value = match;
    delete pick.dataset.want;
    recall.disabled = !names.length;
  };
  update([]);
  return {row, update};
}

// ---------------------------------------------------------------- values (#144)
// Copy values to, Swap values with and Reset to defaults (instance_values.py): an instance's menu
// items, on its panel (Values…) and its node graph box. Copy and swap offer the patch's other
// instances of its module; each is one step of Undo. Named apart from a Group's "Swap with", which
// swaps a Group's inside for a library Group, and from Reset (/reset: back to the patch as saved).
function valuesItems(inst, done) {
  const fill = key => CFG.control[key].replace("{instance}", inst.id);
  const said = r => { if (done) done(r); else if (r && r.ok === false) menubar.dialog("Values", r.error); };
  const others = ((STATE && STATE.instances) || []).filter(i => i.module_id === inst.module_id && i.id !== inst.id);
  // each named so it can't be mistaken: a starter rig's Groups each have a Pattern A and B
  const groups = (STATE && STATE.graph && STATE.graph.groups) || [];
  const named = o => { const g = groups.find(g => (g.members || []).includes(o.id)); return g ? `${o.name} (${g.name})` : o.name; };
  const seen = others.map(named);
  const label = (o, k) => seen.filter(n => n === seen[k]).length > 1 ? `${seen[k]} [${o.id}]` : seen[k];
  const pick = (key, what) => others.map((o, k) => ({label: label(o, k), title: what(label(o, k)),
                                                     fn: async () => said(await send(fill(key), o.id))}));
  const none = others.length ? "" : ` (the patch has no other ${inst.module})`;
  return [
    {label: "Copy values to", enabled: others.length > 0,
     title: "Give another instance of this module these values, modulators and field depths (not its wires or name)" + none,
     items: pick("copy_to", n => `${n} takes ${inst.name}'s values`)},
    {label: "Swap values with", enabled: others.length > 0,
     title: "Swap values, modulators and field depths with another instance of this module (not wires or names)" + none,
     items: pick("swap_with", n => `${inst.name} and ${n} swap values`)},
    {label: "Reset to defaults",
     title: "Every parameter to its module's default, modulators and field depths removed, Min/Max and glide "
       + "times its module's: as a new one starts "
       + "(not the patch as saved)",
     fn: async () => said(await send(fill("defaults")))}];
}
// Copy settings, and Paste settings onto every selected box when this one is among them, else onto
// it alone (#866; Host.copy_settings, paste_settings). The host keeps what was copied, so every
// window pastes the same. done(r): the answer, else a dialog says what needs saying.
function settingsItems(inst, done) {
  const said = done || (r => {
    if (r.ok === false || (r.skipped || []).length) menubar.dialog("Paste settings", r.error || r.message);
  });
  const copied = ((STATE && STATE.copied) || {}).settings;
  const picked = window.graphSelected ? window.graphSelected() : [];
  const onto = picked.includes(inst.id) ? picked : [inst.id];
  return [
    {label: "Copy settings", title: "Its values, modulators and field depths, to paste onto other boxes of its module "
       + "(not its wires, name, Min/Max or glide times)",
     fn: async () => { const r = await api("/api/values", {action: "copy", instance: inst.id});
                       said(r.ok ? {...r, message: `Copied ${inst.name}'s settings`} : r); }},
    {label: onto.length > 1 ? `Paste settings onto ${onto.length} selected boxes` : "Paste settings", enabled: !!copied,
     title: copied ? `${copied.name}'s settings, onto boxes of its module (${copied.module})` : "Copy a box's settings first",
     fn: async () => said(await api("/api/values", {action: "paste", instances: onto}))}];
}
// The same pair for one parameter (Host.copy_parameter, paste_parameter): on its row's menu, a
// Group's Control's (the parameter it plays) and the Perform view's. None for what a copy never carries.
function parameterItems(inst, p) {
  if (["trigger", "text"].includes(p.type) || p.id === CFG.bypass) return [];
  const copied = ((STATE && STATE.copied) || {}).parameter;
  const post = async action => {
    const r = await api("/api/values", {action, instance: inst.id, param: p.id});
    if (r.ok === false || r.note) menubar.dialog(action === "copy" ? "Copy parameter settings" : "Paste parameter settings", r.error || r.note);
  };
  return [
    {label: "Copy parameter settings", title: "Its value, modulator and Min/Max, to paste onto another parameter",
     fn: () => post("copy")},
    {label: "Paste parameter settings" + (copied ? ` (${copied.name})` : ""), enabled: !!copied && copied.type === p.type,
     title: !copied ? "Copy a parameter's settings first"
       : copied.type === p.type ? `${copied.name}'s value, modulator and Min/Max, kept inside this parameter's own range`
       : `${copied.name} is a ${copied.type}, this a ${p.type}: settings go only between parameters of the same type`,
     fn: () => post("paste")}];
}
function valuesButton(inst) {
  const b = Object.assign(document.createElement("button"), {className: "small", textContent: "Values…",
    title: "Copy settings, Paste settings, Copy values to, Swap values with or Reset to defaults"});
  b.onclick = () => {
    const now = ((STATE && STATE.instances) || []).find(i => i.id === inst.id) || inst;
    const r = b.getBoundingClientRect();
    menubar.popup([...settingsItems(now), {separator: true}, ...valuesItems(now)], r.left, r.bottom);
  };
  return b;
}

// ---------------------------------------------------------------- MIDI learn
// Buttons beside a parameter or Trigger: learn a MIDI control for it (the next CC that moves, or
// note or button pressed), see the control it has, clear it. Mappings are the host's (midimap.py).
let midiButtons = [];
// View > MIDI Learn buttons: shown or not, kept in this browser's storage (the app window keeps it
// between runs) and the same in every window, which follow each other through the storage event.
// View > Interface size (#406): the whole page, text and controls, at 100, 125 or 150 %, as the
// host keeps it (settings.py's interface.json; state's "interface"), so every window follows it. It
// is CSS zoom on the root: getBoundingClientRect and pointer events are in the window's px, a
// style's px in the page's own, so code that places an element at the pointer, or moves something
// by the pointer's travel, divides by uiZoom() (unzoom).
let uiSize = 100, uiHeld = 0;              // uiHeld: till then a state from before a change doesn't undo it
const uiZoom = () => uiSize / 100;
const unzoom = v => v / uiZoom();
function interfaceSize(doc) {
  const n = (doc && doc.size) || 100;
  if (n === uiSize) return;
  uiSize = n;
  document.documentElement.style.zoom = n === 100 ? "" : String(n / 100);
  dispatchEvent(new Event("resize"));       // the panes that fit themselves to the window
}
// Mouse navigation (#455, keys.py's MOUSE_CHOICES): how the node graph answers the mouse, as the
// host keeps it (File > Settings > Keys; config's and state's "mouse"), so every window follows it.
// Each choice's first option is the LumenSynth Profile's, and what an unknown value falls back to.
const MOUSE_OPTIONS = {background_drag: ["select", "pan"], pan: ["middle_alt", "middle_right"],
                       wheel: ["zoom", "pan"], selection: ["shift_adds", "mod_adds"]};
let mouseNav = {background_drag: "select", pan: "middle_alt", wheel: "zoom", selection: "shift_adds"};
let mouseNavHeld = 0;                      // as uiHeld
function mouseNavigation(doc) {
  mouseNav = Object.fromEntries(Object.entries(MOUSE_OPTIONS).map(([k, opts]) =>
    [k, doc && opts.includes(doc[k]) ? doc[k] : opts[0]]));
}
// What a click or drag with modifiers does to a selection, as Mouse navigation's Selection
// modifiers say: "add", "remove", or null (none held). The node graph's and the Mapping stage's.
function selectMode(e, nav) {
  const mod = e.ctrlKey || e.metaKey, adds = nav && nav.selection === "mod_adds" ? mod : e.shiftKey;
  if (adds) return "add";
  return (nav && nav.selection === "mod_adds" ? e.shiftKey : mod) ? "remove" : null;
}
window.interfaceReport = () => ({size: uiSize, zoom: document.documentElement.style.zoom || "1"});
const MIDI_LEARN_KEY = "lumensynth.midi_learn";
const midiLearnShown = () => localStorage.getItem(MIDI_LEARN_KEY) !== "off";
function showMidiLearn(on) {
  if (on !== undefined) localStorage.setItem(MIDI_LEARN_KEY, on ? "on" : "off");
  document.body.classList.toggle("no-midi-learn", !midiLearnShown());
  if (midiLearnShown()) buildLearnSlots();
}
addEventListener("storage", e => { if (e.key === MIDI_LEARN_KEY) showMidiLearn(); });    // another window's View
// While MIDI learn is hidden the page builds no learn buttons (#580: the Performance instrument has
// about 13 000): midiLearn leaves a comment in each one's place, which costs no style or layout,
// and showing learn builds them there.
function learnSlot(args) {
  const slot = document.createComment("MIDI learn");
  slot.learn = args;                      // what midiLearn builds there
  return slot;
}
function buildLearnSlots(root = document) {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_COMMENT), slots = [];
  while (walk.nextNode()) if (walk.currentNode.learn) slots.push(walk.currentNode);
  for (const slot of slots) {
    const wrap = slot.built = midiLearn(...slot.learn);    // built: for whoever holds the slot
    if (slot.hidden) wrap.hidden = true;               // a modulator's setting it doesn't have
    slot.replaceWith(wrap);
  }
  if (slots.length && STATE && STATE.midi) updateMidiLearn(STATE.midi, STATE.instances);
}
// A mapping's control as the learn buttons show it: "CC 7", "Note 36", a game controller's
// (#275) "Pad 1 A", "Pad 1 left x", or a DMX channel's (#596) "Art-Net 0/12" ("sACN 1/20+21":
// 16-bit); and in full, for their titles.
const DMX_NAMES = {artnet: "Art-Net", sacn: "sACN"};
function controlName(m) {
  if (m.message === "dmx") return `${DMX_NAMES[m.port]} ${m.universe}/${m.channel}${m.fine ? "+" + (m.channel + 1) : ""}`;
  if (m.port !== "xinput") return (m.message === "cc" ? "CC " : "Note ") + m.number;
  const face = ["a", "b", "x", "y", "lb", "rb", "ls", "rs"].includes(m.control);
  return `Pad ${m.pad} ${face ? m.control.toUpperCase() : m.control.replace(/_/g, " ")}`;
}
function controlTitle(m) {
  if (m.message === "dmx") return `${DMX_NAMES[m.port]} universe ${m.universe}, channel ${m.channel}`
    + (m.fine ? ` (coarse) and ${m.channel + 1} (fine), 16-bit` : "");
  if (m.port !== "xinput") return `${controlName(m)}, channel ${m.channel}, ${m.port}`;
  return controlName(m) + (m.message === "axis" ? `, ${m.mode}${m.invert ? ", inverted" : ""}, deadzone ${m.deadzone}` : "");
}
// A game controller axis's settings (#275): position or speed, invert, deadzone.
function padAxisSettings(addr, value) {
  const box = Object.assign(document.createElement("span"), {className: "pad-axis", hidden: true});
  const mode = document.createElement("select");
  mode.append(new Option("position", "position"), new Option("speed", "speed"));
  mode.title = "Position: the stick is the value. Speed: the stick moves the value, and centered holds it";
  const invert = Object.assign(document.createElement("input"), {type: "checkbox", title: "Invert"});
  const dz = Object.assign(document.createElement("input"), {type: "number", min: 0, max: 0.95, step: 0.05, title: "Deadzone (0..0.95)"});
  dz.style.width = "4em";
  const set = settings => api("/api/midi/pad", {address: addr, value, ...settings});
  mode.onchange = () => set({mode: mode.value});
  invert.onchange = () => set({invert: invert.checked});
  dz.onchange = () => { const v = Number(dz.value); if (dz.value !== "" && v >= 0 && v < 1) set({deadzone: v}); };
  const inv = Object.assign(document.createElement("label"), {title: "Invert"});
  inv.append(invert, "inv");
  box.append(mode, inv, dz);
  box.show = m => {
    box.hidden = !(m && m.message === "axis");
    if (box.hidden) return;
    mode.value = m.mode;
    invert.checked = m.invert;
    if (document.activeElement !== dz) dz.value = m.deadzone;
  };
  return box;
}
function midiLearn(addr, value = null, label = "MIDI") {
  if (!midiLearnShown()) return learnSlot([addr, value, label]);
  const key = addr.toLowerCase();
  const wrap = Object.assign(document.createElement("span"), {className: "midi"});
  const learn = Object.assign(document.createElement("button"), {className: "small", textContent: label});
  const clear = Object.assign(document.createElement("button"), {className: "small", textContent: "×", title: "Clear its mappings (MIDI or game controller, and DMX)"});
  let pad = null;                          // its game controller axis settings: built once it has an axis (most never do)
  let learning = false;
  learn.onclick = () => api("/api/midi/learn", {address: learning ? null : addr, value});
  clear.onclick = () => api("/api/midi/clear", {address: addr, value});
  wrap.append(learn, clear);
  midiButtons.push({wrap, update: midi => {
    // every mapping it has (#596): its MIDI-or-pad control first, then its DMX channel
    const all = (midi.mappings || []).filter(m => m.target === key && (m.value ?? null) == value)
      .sort((a, b) => (a.message === "dmx") - (b.message === "dmx"));
    const m = all.find(m => m.message !== "dmx");
    learning = midi.learning === key && (midi.learning_value ?? null) == value;
    learn.classList.toggle("learning", learning);
    learn.textContent = learning ? "…" : all.length ? (label === "MIDI" ? "" : label + ": ") + all.map(controlName).join(" · ") : label;
    learn.title = learning ? "Move a control on your MIDI controller or game controller, or a fader on a DMX console (click or Esc to stop)"
      : (all.length ? `${all.map(controlTitle).join("; ")}: click to learn another (a MIDI control replaces the MIDI one, a DMX channel the DMX one)`
           : "MIDI learn: click, then move a control (MIDI, a game controller, or a DMX console's fader)");
    setHidden(clear, !all.length);
    if (!pad && m && m.message === "axis") wrap.append(pad = padAxisSettings(addr, value));
    if (pad) pad.show(m);
  }});
  return wrap;
}
// A Router's input buttons (#73): learn a pad for each input on each bus; pressing it cuts that
// input to Program (or puts it on Preview), and its LED shows whether the input is on the bus.
function routerButtons(inst) {
  const group = Object.assign(document.createElement("div"), {className: "group"});
  group.classList.add("midi-buttons");
  group.append(Object.assign(document.createElement("h3"), {textContent: "MIDI buttons"}));
  for (const bus of CFG.router.buses) {
    const row = Object.assign(document.createElement("div"), {className: "param"});
    row.append(Object.assign(document.createElement("label"), {textContent: CFG.router.names[bus] || bus}));
    const addr = CFG.control.param.replace("{instance}", inst.id).replace("{param}", bus);
    inst.inputs.forEach((_, i) => row.append(midiLearn(addr, i + 1, String(i + 1))));
    group.append(row);
  }
  return group;
}
// A Router's buses: a button for each input on Program and on Preview, named for what's wired to
// it, lit while that input is on the bus; a click cuts it to Program (at the quantize point) or puts
// it on Preview. Past ROUTER_INLINE inputs the rows show the selected input and a Pop out button,
// which opens a panel with every input's buttons.
const ROUTER_INLINE = 8;
function routerBuses(inst) {
  const group = Object.assign(document.createElement("div"), {className: "group buses"});
  group.append(Object.assign(document.createElement("h3"), {textContent: "Buses"}));
  const pop = Object.assign(document.createElement("div"), {className: "popover bus-popout", hidden: true});
  const popRows = document.createElement("div");
  const close = Object.assign(document.createElement("button"), {textContent: "Done"});
  close.onclick = () => { pop.hidden = true; };
  pop.append(Object.assign(document.createElement("h3"), {textContent: inst.name}), popRows, close);
  const many = inst.inputs.length > ROUTER_INLINE;
  const rows = [];
  for (const bus of CFG.router.buses) {
    const addr = CFG.control.param.replace("{instance}", inst.id).replace("{param}", bus);
    const make = () => {
      const row = Object.assign(document.createElement("div"), {className: "param bus-row"});
      const p = inst.params.find(q => q.id === bus);
      if (p) row.addEventListener("contextmenu", e => controlMenu(e, inst, p));     // as every parameter's row
      row.append(Object.assign(document.createElement("span"), {className: "label", textContent: CFG.router.names[bus] || bus}));
      const picks = Object.assign(document.createElement("span"), {className: "bus-picks"});
      const buttons = inst.inputs.map((_, i) => {
        const b = Object.assign(document.createElement("button"), {className: `small bus-pick ${bus}`});
        b.onclick = () => { lastBusRouter = inst.id; send(addr, i + 1); };
        picks.append(b);
        return b;
      });
      row.append(picks);
      return {row, buttons};
    };
    const inline = make(), popped = many ? make() : null;
    if (many) {
      const open = Object.assign(document.createElement("button"), {className: "small", textContent: "Pop out", title: "Every input's buttons"});
      open.onclick = () => { pop.hidden = false; };
      inline.row.append(open);
      popRows.append(popped.row);
    }
    group.append(inline.row);
    rows.push({bus, inline, popped});
  }
  group.append(pop);
  // names: what's wired to each input ("" for nothing); selected: each bus's input number;
  // armed: a Take waits, so Preview's input is about to go on air (#395).
  const update = (names, selected, armed) => {
    for (const {bus, inline, popped} of rows) {
      for (const [k, set] of [[0, inline], [1, popped]]) {
        if (!set) continue;
        set.buttons.forEach((b, i) => {
          const on = selected[bus] === i + 1;
          setText(b, `${i + 1}${names[i] ? " " + names[i] : ""}`);
          setTitle(b, names[i] ? `Input ${i + 1}: ${names[i]}` : `Input ${i + 1}: nothing wired`);
          b.classList.toggle("on", on);
          b.classList.toggle("armed", !!armed && on && bus !== CFG.router.buses[0]);    // Preview's, about to cut
          b.classList.toggle("empty", !names[i]);
          setHidden(b, many && k === 0 && !on);       // inline, past ROUTER_INLINE: only the selected one
        });
      }
    }
  };
  return {el: group, update};
}
// Each input's label (#551: a Matrix output's label, a Group's or an instance's name), "" for nothing wired
function routerSources(inst, state) {
  const named = Object.fromEntries(state.instances.map(i => [i.id, i.name]));
  const wires = (state.graph && state.graph.wires) || [];
  return inst.inputs.map((port, k) => {
    const w = wires.find(w => w.to[0] === inst.id && w.to[1] === port);
    return w ? (inst.input_labels || [])[k] || named[w.from[0]] || w.from[0] : "";
  });
}
// An armed learn (#408) says in the status line what it waits for, "Learning: Mixer · crossfade
// (Esc cancels)"; Esc cancels it, and the host gives up by itself after midimap.LEARN_TIMEOUT
// (learning_left counts down), so a learn left armed can't take a control touched mid-show.
let midiLearning = null;
// A learn target as people read it: "Dial · level", with its value or args (a Router's "program 3").
function targetName(target, value, args, instances) {
  const [, id = "", ...rest] = target.split("/").filter(Boolean);
  const inst = instances.find(i => i.id.toLowerCase() === id);
  if (!inst || !rest.length) return [id, ...rest].join(" ").replace(/_/g, " ");
  const p = (inst.params || []).find(q => q.id.toLowerCase() === rest[0]);
  const what = [p ? p.name || p.id.replace(/_/g, " ") : rest[0].replace(/_/g, " "), ...rest.slice(1)];
  if (value != null) what.push(String(value));
  return `${inst.name} · ${[...what, ...(args || [])].join(" ")}`;
}
function learningWhat(midi, instances) {
  return targetName(midi.learning, midi.learning_value, midi.learning_args, instances);
}
let midiShown = "";                       // the mappings and learn the buttons last showed
function updateMidiLearn(midi, instances = []) {
  // A big patch has thousands of learn buttons (13000 in the performance instrument): rewriting
  // them all each poll cost tens of ms and a relayout, so only a change, or a new button, does.
  const shown = JSON.stringify([midi.mappings || [], midi.learning || null, midi.learning_value ?? null]);
  const changed = shown !== midiShown;
  midiShown = shown;
  // a parked card's (cards) are kept, and drawn again once it is back in the page
  midiButtons = midiButtons.filter(b => b.wrap.isConnected || b.wrap.getRootNode().parked);
  for (const b of midiButtons) if (b.wrap.isConnected && (changed || !b.shown)) { b.update(midi); b.shown = true; }
  midiLearning = midi.learning || null;
  const left = midi.learning_left == null ? "" : `, ${Math.ceil(midi.learning_left)} s left`;
  $("learning").textContent = midiLearning ? `Learning: ${learningWhat(midi, instances)} (Esc cancels${left})` : "";
}
addEventListener("keydown", e => {        // Esc cancels an armed learn, and still does what else it does there
  if (e.key !== "Escape" || !midiLearning) return;
  midiLearning = null;
  $("learning").textContent = "";
  api("/api/midi/learn", {address: null});            // the host's learn, which is the one that binds
}, true);

// ---------------------------------------------------------------- Matrix router grid (#87)
// Inputs down the side and outputs across the top, labelled with the names of the instances
// wired to them. A lit cell is live, a striped one waits for the quantize point, an outlined one is
// held for Take (use take on); unwired ports are greyed, each row's spare dashed. Clicking a cell
// routes that input to that output (a parameter change, so it waits for the quantize point, or is
// held for Take); clicking a column's lit (or held) cell sets it to nothing. A cell marked ↻ is a
// Feedback crosspoint (matrix.py: the input would feed back into itself): clicking it asks first,
// Route / Cancel, and Route sends the set confirmed (CFG.matrix.confirm after the value).
// Visible points (#88): each label's × hides its row or column (it still routes); "show all" shows
// every point, hidden ones marked, with a button to show them again. A hidden output that is live
// is counted, so nothing on air is out of sight unnoticed.
// The grid is too big for the Parameters pane, so the pane shows a line saying how many outputs are
// routed, held and waiting, and Show grid shows this Matrix in the Matrix pane (matrixPane), which docks
// and pops out as any pane does.
// A Matrix's Salvos (named sets of crosspoints, kept in the patch), shown while it uses Take:
// Save keeps what is held for Take (or, with nothing held, every output's routing) under the name
// typed; Load holds the chosen Salvo's crosspoints for Take. Over OSC they are always there
// (CFG.control's salvo addresses, and remove), and a load outside Take mode applies at once.
function salvoRow(inst) {
  const el = Object.assign(document.createElement("div"), {className: "salvos", hidden: true});
  const name = Object.assign(document.createElement("input"), {type: "text", placeholder: "salvo name", maxLength: CFG.matrix.max_salvo_name});
  const save = Object.assign(document.createElement("button"), {className: "small", textContent: "Save salvo",
                                                                 title: "Save what is held for Take (with nothing held, every output's routing)"});
  const pick = document.createElement("select");
  const load = Object.assign(document.createElement("button"), {className: "small", textContent: "Load salvo",
                                                                 title: "Hold the Salvo's crosspoints for Take"});
  const addr = action => CFG.control[`salvo_${action}`].replace("{instance}", inst.id);
  save.onclick = () => { if (name.value.trim()) send(addr("save"), name.value.trim()); };
  name.onkeydown = e => { if (e.key === "Enter") save.onclick(); };
  load.onclick = () => { if (pick.value) send(addr("load"), pick.value); };
  el.append("Salvo", name, save, pick, load);
  let seen = "";
  const update = m => {
    setHidden(el, !m.use_take);
    const sig = JSON.stringify(m.salvos);
    if (sig === seen) return;
    seen = sig;
    const was = pick.value;
    pick.replaceChildren(...m.salvos.map(n => new Option(n)));
    if (m.salvos.includes(was)) pick.value = was;
    load.disabled = !m.salvos.length;
  };
  return {el, update};
}
// A Matrix's Filter sets (#640: named copies of its whole Filter, kept in the patch), shown in its
// Filter mode or once it has one: Save keeps the Filter as it is under the name typed, Load makes
// the Filter the chosen set's, Remove takes the set away.
function filterSetRow(inst) {
  const el = Object.assign(document.createElement("div"), {className: "salvos", hidden: true});
  const name = Object.assign(document.createElement("input"), {type: "text", placeholder: "filter set name", maxLength: CFG.matrix.max_salvo_name});
  const button = (text, title, onclick) => Object.assign(document.createElement("button"), {className: "small", textContent: text, title, onclick});
  const addr = action => CFG.control.filter_set.replace("{instance}", inst.id).replace("{action}", action);
  const pick = document.createElement("select");
  const save = button("Save filter set", "Keep which Sources each output offers under this name", () => {
    if (name.value.trim()) send(addr("save"), name.value.trim());
  });
  const load = button("Load", "Make the Filter this set's", () => { if (pick.value) send(addr("load"), pick.value); });
  const remove = button("Remove", "Remove this Filter set (the Filter stays as it is)", () => { if (pick.value) send(addr("remove"), pick.value); });
  name.onkeydown = e => { if (e.key === "Enter") save.onclick(); };
  el.append("Filter set", name, save, pick, load, remove);
  let seen = "";
  const update = (m, editing) => {
    setHidden(el, !editing && !m.filter_sets.length);
    const sig = JSON.stringify(m.filter_sets);
    if (sig === seen) return;
    seen = sig;
    const was = pick.value;
    pick.replaceChildren(...m.filter_sets.map(n => new Option(n)));
    if (m.filter_sets.includes(was)) pick.value = was;
    load.disabled = remove.disabled = !m.filter_sets.length;
  };
  return {el, update};
}
// A PTZ's profile and Learn (ptz.py, ptz_learn.py), through CFG.control.ptz's addresses: a patch
// copy that differs from settings' asks which to keep; Learn sweeps the camera to its end stops,
// or Mark records where it was jogged to; the profile's ranges are edited here, and pan and tilt
// can be set in degrees. What they find or change is the patch's copy until saved to settings.
function ptzRow(inst) {
  const el = Object.assign(document.createElement("div"), {className: "ptz"});
  const act = (action, ...args) => send(CFG.control.ptz.replace("{instance}", inst.id).replace("{action}", action), ...args);
  const button = (text, title, onclick) => Object.assign(document.createElement("button"), {className: "small", textContent: text, title, onclick});
  const line = () => Object.assign(document.createElement("div"), {className: "salvos"});
  const number = (placeholder, width = "6em") => Object.assign(document.createElement("input"), {type: "number", placeholder, style: `width:${width}`});
  const ask = line(), askText = document.createElement("span");
  ask.append(askText, button("Save it to settings", "Keep this patch's profile in settings, under its name", () => act("use", "patch")),
             button("Use settings'", "Use the profile kept in settings, in this patch too", () => act("use", "settings")));
  const learn = line(), said = Object.assign(document.createElement("span"), {className: "dim"});
  learn.append("Learn", button("Sweep", "Drive to each end of pan, tilt and zoom, find the end stops, then go back", () => act("learn", "sweep")),
               button("Cancel", "Stop the sweep and go back", () => act("learn", "cancel")), "Mark",
               ...["left", "right", "down", "up", "wide", "tele"].map(m => button(m, `The camera is at its ${m} end`, () => act("mark", m))), said);
  const deg = line(), panDeg = number("pan °"), tiltDeg = number("tilt °");
  for (const [axis, box] of [["pan", panDeg], ["tilt", tiltDeg]])
    box.onkeydown = e => { if (e.key === "Enter" && box.value !== "") act("degrees", axis, Number(box.value)); };
  deg.append("Degrees", panDeg, tiltDeg);
  const prof = document.createElement("details"), fields = {};
  prof.append(Object.assign(document.createElement("summary"), {textContent: "Profile"}));
  for (const [f, label] of [["pan", "pan (raw)"], ["tilt", "tilt (raw)"], ["zoom", "zoom (raw)"], ["focus", "focus (raw)"],
                            ["pan_degrees", "pan (°)"], ["tilt_degrees", "tilt (°)"]]) {
    const row = line(), lo = number("low"), hi = number("high");
    const set = () => { if (lo.value !== "" && hi.value !== "") act("edit", f, Number(lo.value), Number(hi.value)); };
    lo.onchange = hi.onchange = set;
    row.append(label, lo, hi);
    fields[f] = [lo, hi];
    prof.append(row);
  }
  const saveRow = line(), name = Object.assign(document.createElement("input"), {type: "text", placeholder: "profile name"});
  saveRow.append(name, button("Save to settings", "Keep this profile in settings under this name, and use it", () => act("save", ...(name.value.trim() ? [name.value.trim()] : []))));
  prof.append(saveRow);
  el.append(ask, learn, deg, prof);
  const update = z => {
    ask.hidden = !["differs", "patch only"].includes(z.profile_state);
    askText.textContent = z.profile_state === "differs" ? `This patch's ${z.profile.name} profile differs from the one in settings.`
                                                        : `Settings have no ${z.profile.name} profile.`;
    ask.lastChild.hidden = z.profile_state !== "differs";
    said.textContent = z.learn || z.note || "";
    for (const [axis, box] of [["pan", panDeg], ["tilt", tiltDeg]]) {
      box.disabled = !z.profile[`${axis}_degrees`];
      if (document.activeElement !== box && z.degrees && z.degrees[axis] !== undefined) box.value = z.degrees[axis].toFixed(1);
    }
    for (const [f, [lo, hi]] of Object.entries(fields)) {
      const v = z.profile[f];
      if (document.activeElement === lo || document.activeElement === hi) continue;
      lo.value = v ? +(+v[0]).toFixed(2) : ""; hi.value = v ? +(+v[1]).toFixed(2) : "";
    }
    if (document.activeElement !== name && !name.value) name.placeholder = z.profile.name;
  };
  return {el, update};
}
// A Compositor's layers (#202), top first: what is wired into each, its opacity and its mode. Drag
// a layer by its grip, or move it with ↑ ↓, to change its place in the stack: an order edit
// (edits.py), kept in the patch, which compiles nothing. `rows` gets each layer control's updater.
function layersList(inst, rows) {
  const group = Object.assign(document.createElement("div"), {className: "group layers"});
  group.append(Object.assign(document.createElement("h3"), {textContent: "Layers",
    title: "Top layer first. Drag a layer by its grip to move it up or down the stack"}));
  const list = Object.assign(document.createElement("div"), {className: "layer-list"});
  group.append(list);
  let order = inst.layers.map(l => l.port), dragging = null;      // top first, as shown
  const items = {};
  const move = async top => {
    const r = await api("/api/edit", {edits: [{op: "order", id: inst.id, order: top.slice().reverse()}]});
    if (!r.ok) menubar.dialog("Layers", r.error);
  };
  const step = (port, by) => {
    const o = order.slice(), i = o.indexOf(port), j = i + by;
    if (i < 0 || j < 0 || j >= o.length) return;
    [o[i], o[j]] = [o[j], o[i]];
    move(o);
  };
  const unmark = () => list.querySelectorAll(".drop-above, .drop-below").forEach(e => e.classList.remove("drop-above", "drop-below"));
  for (const layer of inst.layers) {
    const item = Object.assign(document.createElement("div"), {className: "layer"});
    item.dataset.port = layer.port;
    const head = Object.assign(document.createElement("div"), {className: "layer-head"});
    const grip = Object.assign(document.createElement("span"), {className: "grip", textContent: "⠿", draggable: true,
      title: "Drag to move this layer up or down the stack"});
    const name = Object.assign(document.createElement("span"), {className: "layer-name"});
    const up = Object.assign(document.createElement("button"), {className: "small", textContent: "↑", title: "Up a layer"});
    const down = Object.assign(document.createElement("button"), {className: "small", textContent: "↓", title: "Down a layer"});
    up.onclick = () => step(layer.port, -1);
    down.onclick = () => step(layer.port, 1);
    head.append(grip, name, up, down);
    item.append(head);
    for (const pid of [`opacity${layer.number}`, `mode${layer.number}`]) {
      const p = inst.params.find(q => q.id === pid);
      if (!p) continue;
      const [row, update] = control(inst, {...p, name: pid.replace(/\d+$/, "")});
      row.addEventListener("contextmenu", e => controlMenu(e, inst, p));     // as every parameter's row (parameters.js)
      row.classList.add("learnable");
      row.append(midiLearn(CFG.control.param.replace("{instance}", inst.id).replace("{param}", pid)));
      rows[pid] = update;
      item.append(row);
    }
    grip.ondragstart = e => {
      dragging = layer.port;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", layer.port);
      e.dataTransfer.setDragImage(item, 12, 12);
      item.classList.add("dragging");
    };
    grip.ondragend = () => { dragging = null; item.classList.remove("dragging"); unmark(); };
    const above = e => { const r = item.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; };
    item.ondragover = e => {
      if (!dragging || dragging === layer.port) return;
      e.preventDefault();
      unmark();
      item.classList.add(above(e) ? "drop-above" : "drop-below");
    };
    item.ondrop = e => {
      if (!dragging || dragging === layer.port) return;
      e.preventDefault();
      const o = order.filter(p => p !== dragging);
      o.splice(o.indexOf(layer.port) + (above(e) ? 0 : 1), 0, dragging);
      unmark();
      move(o);
    };
    items[layer.port] = {item, name, up, down};
  }
  const update = layers => {
    order = layers.map(l => l.port);
    const shown = [...list.children].map(c => c.dataset.port);
    if (shown.join() !== order.join()) list.replaceChildren(...order.filter(p => items[p]).map(p => items[p].item));
    layers.forEach((l, i) => {
      const it = items[l.port];
      if (!it) return;
      const name = `Layer ${l.number}: ${l.wired ? l.source : "nothing wired"}`;
      setText(it.name, name);
      setTitle(it.name, `${name} (input layer${l.number})`);
      it.item.classList.toggle("unwired", !l.wired);
      if (it.up.disabled !== (i === 0)) it.up.disabled = i === 0;
      if (it.down.disabled !== (i === layers.length - 1)) it.down.disabled = i === layers.length - 1;
    });
  };
  update(inst.layers);
  return {el: group, update};
}

// A Matrix's line in the Parameters pane: what it routes, its Salvos, and Show grid, which selects it
// (so every window's Matrix pane shows it) and shows the Matrix pane if it is hidden.
function matrixGrid(inst) {
  const el = Object.assign(document.createElement("div"), {className: "group"});
  const top = Object.assign(document.createElement("div"), {className: "matrix-head"});
  const summary = Object.assign(document.createElement("span"), {className: "summary"});
  const warn = Object.assign(document.createElement("span"), {className: "warn"});
  const open = Object.assign(document.createElement("button"), {className: "small", textContent: "Show grid",
                                                                  title: "Show this Matrix's grid in the Matrix pane"});
  top.append(Object.assign(document.createElement("h3"), {textContent: "Crosspoints"}), summary, warn, open);
  const salvos = salvoRow(inst);
  el.append(top, salvos.el);
  open.onclick = async () => {
    await selectBox({instance: inst.id});
    if (STATE && (STATE.layout.hidden || []).some(h => h.pane === "matrix")) api("/api/layout", {op: "show", pane: "matrix"});
  };
  function update(m) {
    summary.textContent = matrixSummary(m);
    matrixWarn(warn, m);
    salvos.update(m);
  }
  return {el, update};
}
function matrixSummary(m) {                     // "3 routed · 1 held for Take · 1 waiting"
  const count = (n, what) => n ? [`${n} ${what}`] : [];
  return [...count(m.outputs.filter(o => o.live).length, "routed"),
          ...count(m.outputs.filter(o => o.held !== null).length, "held for Take"),
          ...count(m.outputs.filter(o => o.pending !== null).length, "waiting")].join(" · ") || "nothing routed";
}
function matrixWarn(w, m) {                     // nothing on air out of sight unnoticed
  w.textContent = m.hidden_live ? `${m.hidden_live} hidden output${m.hidden_live > 1 ? "s" : ""} live` : "";
  w.title = m.hidden_live ? "Tick show all to see them" : "";
}

