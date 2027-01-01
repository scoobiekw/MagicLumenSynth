// ---------------------------------------------------------------- Viewers (#75)
// A plain pane per Viewer. Its pictures come over a WebSocket (viewer_feed.py) as raw RGB, bottom
// row first, and are drawn with WebGL, or on a 2D canvas in a browser that has none. The page tells the host which panes it shows and at what
// size: those run (Host.watch); a hidden page shows none. Clicking an instance's head makes it the
// last Preview. Clicking a pane that shows a Tracker's picture picks the dye's hue there (a Key's
// picture: its key colour)
// (the host's pick address, x y, -1..+1 across the picture, +y down; the picture is drawn
// whole, letterboxed by object-fit: contain). window.viewerReport() is what the self-test reads.
// The Outputs window's live pictures (#952) come the same way, onto canvases of its own (viewerPanes.own).
const viewerPanes = (() => {
  const panes = {};                         // viewer id -> {box, canvas, paint, label, draws: [times], cap, tracker}
  let ws = null, root = null, sig = "", sentShow = "";
  const owned = [];         // another pane's own pictures (#952): {canvas, key() (null: none now), drew(key or null)}
  function pick(p, e) {                     // a click on a pane: the point of the picture, to its Tracker or Key
    if (!p.tracker || !p.canvas.width) return;
    const r = p.canvas.getBoundingClientRect(), cw = p.canvas.width, ch = p.canvas.height;
    const k = Math.min(r.width / cw, r.height / ch), w = cw * k, h = ch * k;
    const x = ((e.clientX - r.left - (r.width - w) / 2) / w) * 2 - 1, y = ((e.clientY - r.top - (r.height - h) / 2) / h) * 2 - 1;
    if (Math.abs(x) <= 1 && Math.abs(y) <= 1) send(CFG.control.pick.replace("{instance}", p.tracker), x, y);
  }
  const VS = "attribute vec2 p; varying vec2 uv; void main(){ uv = p * 0.5 + 0.5; gl_Position = vec4(p, 0.0, 1.0); }";
  const FS = "precision mediump float; varying vec2 uv; uniform sampler2D t; void main(){ gl_FragColor = texture2D(t, uv); }";
  // What draws a canvas's pictures: a function of a picture's width, height and RGB bytes, bottom row first
  function painter(canvas) {
    const gl = canvas.getContext("webgl", {antialias: false, alpha: false});
    return gl ? glPainter(canvas, gl) : flatPainter(canvas, canvas.getContext("2d"));
  }
  function fit(canvas, w, h) {
    if (canvas.width === w && canvas.height === h) return false;
    canvas.width = w; canvas.height = h;
    return true;
  }
  function flatPainter(canvas, g) {         // no WebGL (no GPU, or its driver is blocked): slower, the same picture
    return (w, h, rgb) => {
      fit(canvas, w, h);
      const out = g.createImageData(w, h), d = out.data;
      for (let y = 0, o = 0; y < h; y++)
        for (let i = (h - 1 - y) * w * 3, end = i + w * 3; i < end; i += 3, o += 4) {
          d[o] = rgb[i]; d[o + 1] = rgb[i + 1]; d[o + 2] = rgb[i + 2]; d[o + 3] = 255;
        }
      g.putImageData(out, 0, 0);
    };
  }
  function glPainter(canvas, gl) {
    const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); return o; };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(pr); gl.useProgram(pr);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, "p");
    gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
                          [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]])
      gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    return (w, h, rgb) => {
      if (fit(canvas, w, h)) gl.viewport(0, 0, w, h);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, w, h, 0, gl.RGB, gl.UNSIGNED_BYTE, rgb);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
  }
  function showing() {
    const out = {};
    if (document.visibilityState === "hidden") return out;
    const size = (id, el) => {
      const r = el.getBoundingClientRect(), d = window.devicePixelRatio || 1;
      if (r.width > 0 && r.height > 0) out[id] = [Math.round(r.width * d), Math.round(r.height * d)];
    };
    for (const [id, p] of Object.entries(panes)) size(id, p.box);
    for (const o of owned) {
      const asked = o.key();
      if (asked) size(asked, o.canvas);
    }
    return out;
  }
  function tell(force) {
    const show = JSON.stringify({show: showing()});
    if (ws && ws.readyState === 1 && (force || show !== sentShow)) { ws.send(show); sentShow = show; }
  }
  function draw(data) {
    const v = new DataView(data), w = v.getUint32(0, true), h = v.getUint32(4, true), n = v.getUint32(12, true);
    const id = new TextDecoder().decode(new Uint8Array(data, 16, n));
    const mine = owned.find(o => o.key() === id), p = mine || panes[id];
    if (!p) return;
    if (mine && !w) return mine.drew(null);     // no picture there now (viewer_feed.py)
    p.paint = p.paint || painter(p.canvas);
    p.paint(w, h, new Uint8Array(data, 16 + n));
    if (mine) return mine.drew(id);
    p.draws.push(performance.now()); p.count++;
    if (p.draws.length > 400) p.draws.splice(0, 200);
  }
  function connect() {
    ws = new WebSocket(`ws://${location.host}/api/viewers`);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => tell(true);
    ws.onmessage = e => { if (typeof e.data !== "string") draw(e.data); };
    ws.onclose = () => { ws = null; setTimeout(connect, 1000); };
  }
  const resized = new ResizeObserver(() => tell(false));
  function build(viewers) {
    for (const k of Object.keys(panes)) { panes[k].box.remove(); delete panes[k]; }
    for (const v of viewers) {
      const box = Object.assign(document.createElement("div"), {className: "viewer"});
      box.dataset.id = v.id;
      const canvas = document.createElement("canvas");
      const label = Object.assign(document.createElement("span"), {className: "caption"});     // in its pane's bar (tiles)
      box.append(canvas);
      root.append(box);
      panes[v.id] = {box, canvas, paint: painter(canvas), label, draws: [], count: 0, cap: v.refresh_cap, tracker: null};
      canvas.addEventListener("click", e => pick(panes[v.id], e));
      resized.observe(box);
    }
    tell(false);
  }
  let opened = null;                       // the card a click on its line has just opened: {id, at}
  let lastPreview;                         // the instance last-preview was last drawn for
  function update(s) {
    if (!root) {
      root = $("parked");                   // each Viewer's pane: tiles places it
      document.addEventListener("visibilitychange", () => tell(false));
      document.addEventListener("click", e => {
        const head = e.target.closest(".instance .head");
        if (!head) return;
        const instance = head.closest(".instance").dataset.id;      // a card's header: that box, as a click on it in the node graph
        if (e.target.closest("button, input, select, a")) return api("/api/last_preview", {instance});     // a control in it: only the last Preview
        if (head.closest(".folded, .some")) opened = {id: instance, at: performance.now()};
        selectBox({instance, show: false});
      });
      // A double-click on a line of the Parameters pane's list renames that box. The first click opens its card, so
      // the second one would press whatever stands there by then (a Bypass on air): it is taken here instead
      for (const t of ["mousedown", "click", "dblclick"]) document.addEventListener(t, e => {
        if (!opened || e.detail < 2 || performance.now() - opened.at > 800 || !e.target.closest("#instances")) return;
        e.preventDefault(); e.stopPropagation();
        if (t !== "dblclick") return;
        const title = document.querySelector(`#instances .instance[data-id="${CSS.escape(opened.id)}"] .title`);
        if (title) renamePanel(title, opened.id);
        opened = null;
      }, true);
      connect();
    }
    const viewers = s.viewers || [], now = viewers.map(v => v.id).join(",");
    if (now !== sig) { sig = now; build(viewers); }
    for (const v of viewers) {
      const p = panes[v.id];
      p.cap = v.refresh_cap;
      p.tracker = v.picks ? v.shows : null;
      p.canvas.classList.toggle("picks", !!p.tracker);
      p.canvas.title = !p.tracker ? "" : v.picks === "color" ? "Click the screen to set this Key's key color"
                                                             : "Click the dye to set this Tracker's hue";
      const what = v.follows_label || choiceLabel(v.follows);     // an Output's name, when it follows one (#401)
      const label = `${what}${v.shows ? ": " + v.shows : ": nothing"} · ${v.refresh_cap} fps`;
      if (p.label.textContent !== label) { p.label.textContent = label; p.label.title = label; }
    }
    const previewed = s.last_preview;
    const marked = previewed && document.querySelector(`.instance[data-id="${CSS.escape(previewed)}"]`);
    if (s.last_preview !== lastPreview || (marked && !marked.classList.contains("last-preview"))) {   // a change, or rebuilt tiles: a big patch has 100+
      lastPreview = s.last_preview;
      document.querySelectorAll(".instance").forEach(el => el.classList.toggle("last-preview", el.dataset.id === s.last_preview));
    }
    afterLayout("viewers", () => tell(false));     // it reads the panes' sizes: once per frame, not mid-render
  }
  // per Viewer pane this window shows: its refresh cap, frames drawn, and frames a second over the
  // last 2 s it drew
  window.viewerReport = () => Object.entries(panes).filter(([, p]) => p.box.closest("#tiles")).map(([id, p]) => {
    const t = performance.now(), recent = p.draws.filter(d => t - d <= 2000);
    const span = p.draws.length ? Math.min(2000, t - p.draws[0]) : 0;
    return {id, cap: p.cap, frames: p.count, seconds: span / 1000,
            fps: span >= 1000 ? recent.length / (span / 1000) : 0};
  });
  function ownPicture(pane) { owned.push(pane); resized.observe(pane.canvas); }     // told as its size changes
  return {update, own: ownPicture, box: id => panes[id] ? panes[id].box : null, caption: id => panes[id] ? panes[id].label : null};
})();
