// ------------------------------------------------------------ drawing: TouchOSC's look, as DOM
const stage = $("stage");
let W = 1024, H = 768;
const rgba = (c, a = 1) => `rgba(${Math.round(c.r * 255)},${Math.round(c.g * 255)},${Math.round(c.b * 255)},${(c.a ?? 1) * a})`;
const DIM = 0.25;                   // a control's background: its colour this opaque (TouchOSC's)
const BAR = 0.5;                    // a fader's bar
const dirty = new Set();
function redraw(node) { if (node.el) dirty.add(node); }
function svg(node, inner) {
  return `<svg viewBox="0 0 ${Math.max(1, node.frame.w)} ${Math.max(1, node.frame.h)}" preserveAspectRatio="none">${inner}</svg>`;
}
function rect(x, y, w, h, fill, r) {
  return `<rect x="${x}" y="${y}" width="${Math.max(0, w)}" height="${Math.max(0, h)}" rx="${r}" fill="${fill}"/>`;
}
// TouchOSC's outline: its outlineStyle 1 (the default) brackets the corners, 0 and 2 run round the frame
function edge(x, y, w, h, colour, style) {
  if (style === 1) {
    const k = Math.min(7, w / 3, h / 3), x1 = x + w - 0.5, y1 = y + h - 0.5, x0 = x + 0.5, y0 = y + 0.5;
    return `<path d="M${x0} ${y0 + k}V${y0}H${x0 + k}M${x1 - k} ${y0}H${x1}V${y0 + k}M${x1} ${y1 - k}V${y1}H${x1 - k}M${x0 + k} ${y1}H${x0}V${y1 - k}" fill="none" stroke="${colour}" stroke-width="1.5"/>`;
  }
  return `<rect x="${x + 0.5}" y="${y + 0.5}" width="${Math.max(0, w - 1)}" height="${Math.max(0, h - 1)}" fill="none" stroke="${colour}" stroke-width="1"/>`;
}
const ROUND = 3;                    // corners (TouchOSC's cornerRadius 1)
function draw(node) {
  const el = node.el, p = node.props, f = p.frame || {x: 0, y: 0, w: 0, h: 0};
  el.style.left = f.x + "px"; el.style.top = f.y + "px"; el.style.width = f.w + "px"; el.style.height = f.h + "px";
  if (el.classList.contains("h") === node.visible) {
    el.classList.toggle("h", !node.visible);
    if (node.type === "GROUP") document.dispatchEvent(new Event("popout"));     // maybe one opened or closed (viewers.js)
  }
  el.classList.toggle("i", node.interactive && node.visible && INTERACTIVE.has(node.type));
  const c = p.color || Color(1, 1, 1), w = f.w, h = f.h, bg = p.background !== false;
  const r = (p.cornerRadius ?? 1) * ROUND, style = p.outlineStyle ?? 1;
  const outline = p.outline ? edge(0, 0, w, h, rgba(c), style) : "";
  const back = bg ? rect(0, 0, w, h, rgba(c, DIM), r) : "";
  const v = node.vals;
  switch (node.type) {
    case "GROUP":
      el.style.background = bg ? rgba(c) : "transparent";
      return;
    case "BOX":
      el.firstChild.innerHTML = svg(node, (bg ? rect(0, 0, w, h, rgba(c), p.shape === 2 ? Math.min(w, h) / 2 : r) : "") + outline);
      return;
    case "LABEL": {
      const t = el.firstChild;
      t.textContent = v.text ?? "";
      const tc = p.textColor || Color(1, 1, 1);
      t.style.color = rgba(tc);
      t.style.fontSize = (p.textSize || 14) + "px";
      t.style.justifyContent = ["", "flex-start", "center", "flex-end"][p.textAlignH ?? 2] || "center";
      t.style.alignItems = ["", "flex-start", "center", "flex-end"][p.textAlignV ?? 2] || "center";
      t.style.background = bg ? rgba(c, DIM) : "transparent";
      t.style.boxShadow = p.outline ? `inset 0 0 0 2px ${rgba(c)}` : "none";     // a Bypass's "Bypassed" box (#727)
      return;
    }
    case "BUTTON": {
      const on = (v.x || 0) > 0, shown = picture(node);
      if (shown) {                  // its picture under a frame in its colour (white: the one routed), lit while pressed
        el.firstChild.innerHTML = svg(node, (on ? rect(0, 0, w, h, rgba(c, 0.55), r) : "") +
          `<rect x="1.5" y="1.5" width="${Math.max(0, w - 3)}" height="${Math.max(0, h - 3)}" rx="${r}" fill="none" stroke="${rgba(c)}" stroke-width="3"/>`);
      } else el.firstChild.innerHTML = svg(node, (on ? rect(0, 0, w, h, rgba(c), r) : back) + outline);
      return;
    }
    case "FADER": {                 // a track, the bar up to its value, and a square handle on it
      const x = Math.max(0, Math.min(1, v.x || 0)), o = p.orientation ?? 0;
      const vertical = o === 0 || o === 2, flip = o === 2 || o === 3;
      const long = vertical ? h : w, thick = vertical ? w : h;
      if (node.turned !== undefined) {          // a wheel (#688), seen edge-on: its lines go round as it turns
        el.firstChild.innerHTML = svg(node, wheel(long, thick, vertical, (flip ? -1 : 1) * node.turned, c, r) + outline);
        return;
      }
      const knob = handle(node);
      const at = (knob / 2) + (long - knob) * (flip ? 1 - x : x);       // the handle's middle, from the start
      let s = back;
      if (p.grid !== false && (p.gridSteps ?? 13) > 1) {
        const gc = rgba(p.gridColor || Color(0, 0, 0, 0.25)), n = p.gridSteps ?? 13, tick = thick * 0.3;
        for (let k = 1; k < n; k++) {
          const g = long * k / n;
          s += vertical ? `<line x1="0" x2="${tick}" y1="${g}" y2="${g}" stroke="${gc}"/><line x1="${w - tick}" x2="${w}" y1="${g}" y2="${g}" stroke="${gc}"/>`
                        : `<line y1="0" y2="${tick}" x1="${g}" x2="${g}" stroke="${gc}"/><line y1="${h - tick}" y2="${h}" x1="${g}" x2="${g}" stroke="${gc}"/>`;
        }
      }
      if (p.bar !== false) {
        const mid = p.centered ? long / 2 : (flip ? long : 0);
        const a = Math.min(mid, at), b = Math.max(mid, at);
        s += vertical ? rect(0, h - b, w, b - a, rgba(c, BAR), r) : rect(a, 0, b - a, h, rgba(c, BAR), r);
      }
      if (knob) {
        s += vertical ? rect(0, h - at - knob / 2, w, knob, rgba(c), r) + rect(0, h - at - 1, w, 2, "rgba(255,255,255,.35)", 0)
                      : rect(at - knob / 2, 0, knob, h, rgba(c), r) + rect(at - 1, 0, 2, h, "rgba(255,255,255,.35)", 0);
      }
      el.firstChild.innerHTML = svg(node, s + outline);
      return;
    }
    case "XY": {
      const k = Math.min(26, Math.min(w, h) / 4);
      const x = v.x ?? 0.5, y = v.y ?? 0.5, px = k / 2 + (w - k) * x, py = k / 2 + (h - k) * (1 - y);
      let s = back;
      const gc = rgba(p.gridColor || Color(0, 0, 0, 0.25)), nx = p.gridStepsX ?? 10, ny = p.gridStepsY ?? 10;
      if (p.gridX !== false) for (let i = 1; i < nx; i++) s += `<line y1="0" y2="${h}" x1="${w * i / nx}" x2="${w * i / nx}" stroke="${gc}"/>`;
      if (p.gridY !== false) for (let i = 1; i < ny; i++) s += `<line x1="0" x2="${w}" y1="${h * i / ny}" y2="${h * i / ny}" stroke="${gc}"/>`;
      if (p.lines !== false) s += `<line x1="${px}" x2="${px}" y1="0" y2="${h}" stroke="${rgba(c)}"/><line y1="${py}" y2="${py}" x1="0" x2="${w}" stroke="${rgba(c)}"/>`;
      if (p.cursor !== false) s += rect(px - k / 2, py - k / 2, k, k, rgba(c), r);
      el.firstChild.innerHTML = svg(node, s + outline);
      return;
    }
    case "RADIAL": {                // a ring filling clockwise from the top (a hold's)
      const x = Math.max(0, Math.min(1, v.x || 0)), cx = w / 2, cy = h / 2, rr = Math.max(1, Math.min(w, h) / 2 - 2);
      let s = bg ? `<circle cx="${cx}" cy="${cy}" r="${rr}" fill="none" stroke="${rgba(c, DIM)}" stroke-width="2"/>` : "";
      if (x > 0) {
        const a0 = -Math.PI / 2, a1 = a0 + Math.min(x, 0.9999) * 2 * Math.PI;
        s += `<path d="M ${cx + rr * Math.cos(a0)} ${cy + rr * Math.sin(a0)} A ${rr} ${rr} 0 ${x > 0.5 ? 1 : 0} 1 ${cx + rr * Math.cos(a1)} ${cy + rr * Math.sin(a1)}" fill="none" stroke="${rgba(c)}" stroke-width="2"/>`;
      }
      el.firstChild.innerHTML = svg(node, s);
      return;
    }
    case "RADIO": {                 // its steps, the one picked in its colour
      const n = Math.max(1, node.steps), o = p.orientation ?? 1, across = o === 1 || o === 3;
      const pick = Math.floor(v.x ?? 0);
      let s = "";
      for (let k = 0; k < n; k++) {
        const at = (o === 2 || o === 3) ? n - 1 - k : k;
        const [bx, by, bw, bh] = across ? [w * at / n + 1, 0, w / n - 2, h] : [0, h * at / n + 1, w, h / n - 2];
        const url = thumbUrl(node.stepPictures[k]);
        if (url) {                  // its picture (#768) over its dim fill, framed in its colour where picked
          if (bg) s += rect(bx, by, bw, bh, rgba(c, DIM), r);
          s += `<image href="${url.replace(/&/g, "&amp;")}" x="${bx}" y="${by}" width="${Math.max(0, bw)}" height="${Math.max(0, bh)}" preserveAspectRatio="xMidYMid slice" opacity=".75"/>`;
          if (k === pick) s += `<rect x="${bx + 1.5}" y="${by + 1.5}" width="${Math.max(0, bw - 3)}" height="${Math.max(0, bh - 3)}" rx="${r}" fill="none" stroke="${rgba(c)}" stroke-width="3"/>`;
        } else if (k === pick) s += rect(bx, by, bw, bh, rgba(c), r) + (p.outline ? edge(bx, by, bw, bh, rgba(c), style) : "");
        else if (bg) s += rect(bx, by, bw, bh, rgba(c, DIM), r) + (p.outline ? edge(bx, by, bw, bh, rgba(c), style) : "");
      }
      el.firstChild.innerHTML = svg(node, s);
      return;
    }
    default:
      el.firstChild.innerHTML = svg(node, back + outline);
  }
}
// A wheel seen edge-on: a cylinder lying across the control, its lines round it WHEEL_LINES to the turn. A line at angle
// a from the middle of what is seen stands sin(a) of the way to the end, and shows thinner and fainter the nearer the
// end it is, as a rim's does; the ends are shaded. `turned`: how far it has turned, in its own lengths (a finger moves
// the rim under it, so a length is 2 radians).
const WHEEL_LINES = 28;
function wheel(long, thick, vertical, turned, c, r) {
  const R = long / 2, step = 2 * Math.PI / WHEEL_LINES;
  let s = rect(0, 0, vertical ? thick : long, vertical ? long : thick, rgba(c, DIM), r);
  for (let k = 0; k < 4; k++) {                 // the rim curving away at each end
    const d = long * 0.05 * (k + 1) / 4, shade = `rgba(0,0,0,${0.16})`;
    for (const at of [0, long - d]) s += vertical ? rect(0, at, thick, d, shade, 0) : rect(at, 0, d, thick, shade, 0);
  }
  const first = ((turned * 2) % step + step) % step - Math.PI / 2;
  for (let a = first; a < Math.PI / 2; a += step) {
    const along = vertical ? R - R * Math.sin(a) : R + R * Math.sin(a), face = Math.cos(a);
    const line = `stroke="${rgba(c, 0.25 + 0.7 * face)}" stroke-width="${(0.6 + 1.8 * face).toFixed(2)}"`;
    s += vertical ? `<line x1="1" x2="${thick - 1}" y1="${along.toFixed(2)}" y2="${along.toFixed(2)}" ${line}/>`
                  : `<line y1="1" y2="${thick - 1}" x1="${along.toFixed(2)}" x2="${along.toFixed(2)}" ${line}/>`;
  }
  return s;
}
const INTERACTIVE = new Set(["BUTTON", "FADER", "XY", "RADIO", "RADIAL", "ENCODER"]);
function repictureAll() {          // a followed crosspoint rerouted: the pictures that follow one again
  if (root) each(root, n => { if (n.repicture) n.repicture(); });
}
// a button's thumbnail (#768): an <img> under its drawing, its URL changed with the picture's version
// (cached for good by the browser); none until the host has a picture for it
function thumbUrl(id) {            // its picture's URL, or null while the host has none
  const v = id ? thumbs[id] : undefined;
  return v === undefined ? null : `/thumb/${encodeURIComponent(id)}?k=${encodeURIComponent(CODE)}&v=${encodeURIComponent(v)}`;
}
function picture(node) {
  const src = thumbUrl(node.pictureId);
  let img = node.el.querySelector(":scope>img");
  if (src === null || src === node.failedSrc) { if (img) img.remove(); return false; }
  if (!img) {
    img = document.createElement("img");
    img.alt = ""; img.draggable = false; img.decoding = "async";
    img.onerror = () => {                       // gone meanwhile: the plain button, till the next version
      node.failedSrc = img.getAttribute("src");
      img.remove(); redraw(node);
    };
    node.el.style.isolation = "isolate";        // its drawing over the picture, under the nodes after it
    node.el.firstChild.style.zIndex = "1";
    node.el.append(img);
  }
  if (img.getAttribute("src") !== src) img.setAttribute("src", src);
  return true;
}
function thumbsHeard(t) {
  const old = thumbs;
  thumbs = t || {};
  const moved = id => id && old[id] !== thumbs[id];
  if (root) each(root, n => { if (moved(n.pictureId) || n.stepPictures.some(moved)) redraw(n); });
}

// what is seen of a popout: a picker's, Timing's or a button's panel, an XY's sources, a menu
const POPOUT = /_(panel|popout\d*|pop)_back$|^menu_.*_panel$|_sources$/;
function build(node, into) {
  const el = document.createElement("div");
  el.className = POPOUT.test(node.name) && (node.type === "BOX" || node.type === "GROUP") ? "n pop" : "n";
  node.el = el;
  el.__node = node;
  if (node.type !== "GROUP") {
    const inner = document.createElement("div");
    if (node.type === "LABEL") inner.className = "t";
    else inner.style.cssText = "position:absolute;inset:0";
    el.append(inner);
  }
  draw(node);
  into.append(el);
  for (const c of node.children) build(c, el);
  if (INTERACTIVE.has(node.type)) touchable(node);
}
