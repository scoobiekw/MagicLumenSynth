// Keys (#204, docs/adr/0010): every bound key comes from the host's table of Actions (keys.py,
// sent with the menu: menu.py build's "keys"); a handler registers by Action id (keyBindings.on)
// and one dispatcher runs it, and no other page code checks a bindable key (a test guards it).
// An Action with no handler of its own runs the menu item of that action, if this window's menu
// has it, enabled.
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || "");
function isTyping(t) {      // a field the key types into: no pane's or Performing key acts there
  return !!t && (/^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName) || !!t.isContentEditable);
}
// Right-click (#718): whether the web view's own menu (Cut, Copy, Paste) shows: on a field text is
// typed into, the Paste Shadertoy shader dialog's among them, and on selected text. In the app
// window nowhere else, where it would offer Back, Reload and Save as (window.native_context_menus
// switches it on); a browser keeps its own menu everywhere.
function nativeMenu(t, selected) {
  if (selected) return true;
  if (!t) return false;
  if (t.isContentEditable || t.tagName === "TEXTAREA") return true;
  return t.tagName === "INPUT" && /^(|text|search|url|email|password|number|tel)$/.test((t.type || "").toLowerCase());
}
function selectedAt(t) {    // the selected text, if the right-click is on it (not a selection elsewhere)
  const s = window.getSelection();
  return s && !s.isCollapsed && t && s.containsNode(t, true) ? String(s) : "";
}
document.addEventListener("contextmenu", e => {     // after the page's own menus, which prevent it
  if (window.pywebview && !e.defaultPrevented && !nativeMenu(e.target, selectedAt(e.target))) e.preventDefault();
});
// Whether a keydown is `binding` (keys.py: "Mod+Shift+S"): exactly its modifiers held (Mod: Cmd
// on a Mac, else Ctrl); a letter by the character, a digit by the key (top row or number pad),
// a named key by e.code. A letter goes by its place (e.code) only on a layout whose key isn't a
// Latin letter (Russian, Greek), as the browsers' own Ctrl+C does.
function keyMatches(binding, e, mac) {
  const parts = binding.split("+"), key = parts.pop(), has = m => parts.includes(m);
  const ctrl = has("Ctrl") || (has("Mod") && !mac), meta = has("Meta") || (has("Mod") && mac);
  if (!!e.ctrlKey !== ctrl || !!e.metaKey !== meta || !!e.altKey !== has("Alt") || !!e.shiftKey !== has("Shift")) return false;
  if (/^[A-Z]$/.test(key)) {                // a layout without Latin letters: by the key's place
    return /^[a-z]$/i.test(e.key || "") ? e.key.toUpperCase() === key : e.code === "Key" + key;
  }
  // a digit by the key, the top row's or the number pad's, but not a number-pad key that isn't a
  // digit just now (Windows' Shift with NumLock on: PageDown, and no Shift); a family's any of 1-9
  const digit = key === "1-9" ? "[1-9]" : /^[0-9]$/.test(key) ? key : null;
  if (digit) {
    return new RegExp(`^Digit${digit}$`).test(e.code || "")
      || (new RegExp(`^Numpad${digit}$`).test(e.code || "") && (/^[0-9]$/.test(e.key || "") || !!e.shiftKey));
  }
  return e.code === key;
}
function keyDigit(e) {      // the digit a family's key is (Preview input n's n), or null
  const m = /^(?:Digit|Numpad)([0-9])$/.exec(e.code || "");
  return m ? Number(m[1]) : null;
}
// The binding a keydown is, written as keys.py writes them and as keyMatches reads them, for File >
// Settings > Keys' capture (#454): null for a modifier alone (the key comes next) or a key the
// table can't hold. Off a Mac Ctrl is Mod and the Windows key Meta; on one Cmd is Mod.
function keyBinding(e, mac) {
  const named = /^(?:F(?:[1-9]|1[0-2])|Space|Delete|Backspace|Tab|Escape|Enter|Insert|Home|End|PageUp|PageDown|Arrow(?:Up|Down|Left|Right)|Minus|Equal|Comma|Period|Slash|Semicolon|Quote|Bracket(?:Left|Right)|Backslash|Backquote)$/;
  const code = e.code || "", digit = /^(?:Digit|Numpad)([0-9])$/.exec(code), letter = /^Key([A-Z])$/.exec(code);
  const key = digit ? digit[1] : /^[a-z]$/i.test(e.key || "") ? e.key.toUpperCase() : letter ? letter[1]
    : named.test(code) ? code : null;
  if (!key) return null;
  const mods = [[mac ? e.metaKey : e.ctrlKey, "Mod"], [mac && e.ctrlKey, "Ctrl"], [e.altKey, "Alt"],
                [e.shiftKey, "Shift"], [!mac && e.metaKey, "Meta"]];
  return [...mods.filter(([held]) => held).map(([, m]) => m), key].join("+");
}
// The id of the Action in `table` (keys.py's) that a keydown runs, looking in `scopes` in turn
// (a pane's binding wins over a Global one), or null. A held key's repeats run only an Action
// that repeats.
function keyAction(table, e, scopes, mac) {
  for (const scope of scopes) {
    for (const a of table) {
      if (a.scope === scope && (!e.repeat || a.repeats) && a.keys.some(k => keyMatches(k, e, mac))) return a.id;
    }
  }
  return null;
}
// The Scopes a keydown on `t` may run, first to last (GLOSSARY.md, "Scope"): the pane that has the
// focus, whose key wins, then Global, then Performing. A text field and an open menu take every key
// but the Global ones; a dialog every key but those and its own pane's (it has none).
function keyScopes(t, pane, menuOpen) {
  if (menuOpen || isTyping(t)) return ["global"];
  const inDialog = !!(t && t.closest && t.closest("dialog"));
  return [...(pane ? [pane] : []), "global", ...(inDialog ? [] : ["performing"])];
}
const keyBindings = (() => {
  const handlers = {}, panes = [];
  const held = new Set();                   // the keys down whose press ran an Action, till their keyup
  let table = [];
  let capturing = null;                     // File > Settings > Keys waits for a key: {got, cancel}
  function onKey(e) {
    if (capturing) {                        // nothing runs: the key is the one being bound (Esc: none)
      e.preventDefault(); e.stopImmediatePropagation();
      const b = keyBinding(e, MAC), {got, cancel} = capturing;
      if (b) { capturing = null; b === "Escape" ? cancel() : got(b); }
      return;
    }
    const pane = panes.find(p => p.el.contains(e.target));
    const menuOpen = !!document.querySelector(".menu");
    const scopes = keyScopes(e.target, pane && pane.scope, menuOpen);
    // an Action of the pane's that its fields leave to it too (inFields: Duplicate, #959)
    if (pane && !menuOpen && !scopes.includes(pane.scope)) {
      const own = handlers[keyAction(table, e, [pane.scope], MAC)];
      if (own && own.inFields) scopes.unshift(pane.scope);
    }
    for (const scope of scopes) {
      const id = keyAction(table, e, [scope], MAC);
      if (!id) continue;
      const h = handlers[id];
      // false: not now (the node graph's Esc outside a Group), and the key goes on to the next Scope
      // or to the page; a menu item: false when this window's menu hasn't it (a pane window's Ctrl+S)
      const ran = h ? h.fn(e, keyDigit(e)) !== false : menubar.runAction(id);
      if (!ran) continue;
      if (!h || !h.keepDefault) e.preventDefault();
      // nothing else's, not even the menu bar's listener beside this one (which would close the add
      // menu Tab just opened): keyBindings starts before it
      e.stopImmediatePropagation();
      if (!e.repeat) held.add(e.code);
      return;
    }
    if (!e.repeat) held.delete(e.code);
    else if (held.has(e.code)) { e.preventDefault(); e.stopImmediatePropagation(); }   // held: once, and nothing else
  }
  return {
    // fn(e, digit) runs Action `id` (digit: a family's n); it returns false when it doesn't apply
    // now. keepDefault: the browser's own action follows (Paste's paste event). inFields: it runs from a
    // field of its pane too.
    on(id, fn, {keepDefault = false, inFields = false} = {}) { handlers[id] = {fn, keepDefault, inFields}; },
    pane(scope, el) { panes.push({scope, el}); },           // its Scope's keys while the focus is inside el
    set(t) { table = t || []; },
    // got(binding) gets the next key pressed, or cancel() an Esc; null: stop waiting
    capture(got, cancel = () => {}) { capturing = got ? {got, cancel} : null; },
    start() {
      addEventListener("keydown", onKey, true);               // capture: before any pane's own
      addEventListener("keyup", e => held.delete(e.code), true);
      addEventListener("blur", () => held.clear());          // its keyup goes to another window
    },
  };
})();

// Esc brings the app's windows back from Fullscreen (F11 does both), once nothing else wants it: not
// with a menu, a dialog, a text field or an armed MIDI Learn there as it is pressed, nor where the
// page did something with it. A browser does so by itself.
let escBusy = false;
addEventListener("keydown", e => {
  if (e.key === "Escape") escBusy = isTyping(e.target) || !!midiLearning || !!document.querySelector(".menu, dialog[open]");
}, true);
addEventListener("keydown", e => {
  if (e.key !== "Escape" || e.repeat || escBusy || e.defaultPrevented) return;
  const api = window.pywebview && window.pywebview.api;
  if (api && api.leave_fullscreen) api.leave_fullscreen(WINDOW);
});

// The Performing keys (#399, keys.py's Performing scope): Space takes on a Bus router, 1-9 put an
// input on its Preview, Shift+1-9 cut one to its Program (at its quantize point, as its buttons
// do), T taps the tempo. Each sends what the page's own button (and OSC) sends; T not while the
// Mapping view has the focus (there it is its test card).
function isBusRouter(inst) {
  return !!(inst.inputs || []).length && CFG.router.buses.every(b => inst.params.some(p => p.id === b));
}
let lastBusRouter = null;       // the Bus router selected or used last (performRouter)
// What Performing Action `id` sends ([address, value...]) on `router` (its instance, or null), or
// null when it can't: n is Preview/Program input n's, only an input it has, as its buttons offer
// (past the last shows black)
function performSend(id, n, router) {
  if (id === "tap_tempo") return [CFG.control.tap];
  if (!router) return null;
  if (id === "take") return [paramAddress(router.id, "take"), 1];
  if (!n || n > (router.inputs || []).length) return null;
  return [paramAddress(router.id, CFG.router.buses[id === "program_input" ? 0 : 1]), n];
}
// The Bus router the keys act on: the node graph's selected box if it is one, else the one
// selected or used last while it is still there, else the patch's only one (none with several).
function performRouter(state, last) {
  const routers = (state.instances || []).filter(isBusRouter).map(i => i.id);
  const sel = state.selection && state.selection.instance;
  if (routers.includes(sel)) return sel;
  if (routers.includes(last)) return last;
  return routers.length === 1 ? routers[0] : null;
}
function performKeys() {
  for (const id of ["take", "preview_input", "program_input", "tap_tempo"]) {
    keyBindings.on(id, (e, n) => {
      if (!STATE || (id === "tap_tempo" && e.target.closest && e.target.closest(".map-stage"))) return false;
      const rid = performRouter(STATE, lastBusRouter), router = STATE.instances.find(i => i.id === rid) || null;
      const it = performSend(id, n, router);
      if (!it) return false;
      if (id !== "tap_tempo") lastBusRouter = rid;
      send(...it);
    });
  }
}

