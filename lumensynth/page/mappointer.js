// ---------------------------------------------------------------- the pointer on the wall (MagicLumenSynth#962)
// While the mouse is over an open output's Output view in the Outputs window and its Edit is on, the
// host is told where, as shares of the stage's frame (so also zoomed and panned), and edit mode draws a
// pointer there (Host.map_pointer). Over All outputs it is the same, on the output whose viewport the
// mouse is on, where that part of the picture shows (mapping.js: wallPoint). Where the mouse points is worked out again from the page as it
// is (what is under it, which Mapping and view the pane shows, Edit) after each of its events and a
// few times a second, so a view moved under a still mouse, a pane hidden or a dialog over it all
// count. One request at a time, always the newest place, at most one a drawn frame; a mouse held
// still is said again, as the host drops it CFG.mapping.pointer_hold s after the last it heard.
(() => {
  let mouse = null;             // {x, y}: where it is in the window; null: not in it
  let told = null;              // {id, at}: what the host was last told to draw, or null
  let toldAt = 0, asking = false, due = false;

  function pointed() {          // {id, at}: what the mouse points at now, or null
    if (!mouse || !window.mappingReport) return null;
    // the output's stage is the pane's last: Both puts the input's above it
    const stage = [...document.querySelectorAll("#mapping .map-stage")].at(-1);
    if (!stage || !stage.contains(document.elementFromPoint(mouse.x, mouse.y))) return null;
    const s = stage.getBoundingClientRect();
    if (mouse.x < s.left || mouse.x > s.right || mouse.y < s.top || mouse.y > s.bottom) return null;
    const {mapping, view, both} = mappingReport();
    if (!mapping || (!both && !["to", "all"].includes(view))) return null;
    const f = stage.querySelector(".map-frame").getBoundingClientRect();
    if (!f.width || !f.height) return null;
    const at = [(mouse.x - f.left) / f.width, (mouse.y - f.top) / f.height];
    if (view === "all") return mappingPane.wallPoint(at);
    const inst = STATE && STATE.instances.find(i => i.id === mapping);
    if (!inst || !inst.params.some(p => p.id === "edit" && p.value)) return null;
    return {id: mapping, at};
  }
  async function tell() {
    due = false;
    if (asking) return;                             // its answer comes back here
    const now = pointed();
    if (!now && !told) return;
    const same = now && told && now.id === told.id && now.at.every((v, i) => v === told.at[i]);
    if (same && performance.now() - toldAt < CFG.mapping.pointer_hold * 500) return;
    const body = now || {id: told.id, at: null};
    told = now; toldAt = performance.now(); asking = true;
    try { await api("/api/map_pointer", body); }
    catch (err) { /* the app gone or the link lost: the host drops it by itself */ }
    asking = false;
    soon();                                         // moved since: the newest goes
  }
  function soon() {
    if (!due) { due = true; requestAnimationFrame(tell); }
  }
  function seen(e) { mouse = {x: e.clientX, y: e.clientY}; soon(); }
  function gone() { mouse = null; soon(); }

  for (const type of ["pointermove", "pointerdown", "pointerup", "wheel"]) addEventListener(type, seen, {capture: true, passive: true});
  addEventListener("pointerup", e => { if (e.pointerType === "touch") gone(); }, true);   // a finger lifted
  addEventListener("pointercancel", gone, true);
  document.documentElement.addEventListener("pointerleave", gone);        // out of the window
  addEventListener("blur", gone);                   // another window in front: it may be over the mouse
  setInterval(() => { if (mouse || told) soon(); }, 250);
})();
