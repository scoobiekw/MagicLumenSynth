// ---------------------------------------------------------------- Now playing (#905)
// The running Media as now_playing.py lists them, drawn the same in the app's pane (panels.js) and on
// the read-only page others open (now_playing.html): this file only draws, and sends nothing.
const NOW_PLAYING_STATES = {paused: "Paused", stopped: "Stopped", ended: "Ended", waiting: "Waiting for the show"};
const NOW_PLAYING_LOOPS = {loop: "Loops", ping_pong: "Ping-pong"};
const NOW_PLAYING_LAST = [10, 30];         // s remaining from which a line stands out
function nowPlayingTime(seconds) {         // 75.25 -> "1:15", 3723 -> "1:02:03" (cut, as Media's own bar)
  const s = Math.floor(Math.max(0, seconds) + 1e-6), two = n => String(n).padStart(2, "0");
  return s < 3600 ? `${Math.floor(s / 60)}:${two(s % 60)}` : `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}
// What is left of a line `ahead` seconds after it was read: round again for a loop, or back from its turn
function nowPlayingLeft(line, ahead) {
  if (line.state !== "playing") return line.remaining;
  const left = line.remaining - ahead;
  if (left >= 0 || line.loop === "once" || line.total <= 0) return Math.max(0, left);
  return line.total - (-left % line.total);
}
// 10 or 30 for a line in its last seconds, else 0. A loop shorter than that is always in them: never.
function nowPlayingLast(line, left) {
  if (line.state !== "playing") return 0;
  return NOW_PLAYING_LAST.find(n => left <= n && (line.loop === "once" || line.total > n)) || 0;
}
// {take(answer, when): the list as it was `answer.age` s before `when` (performance.now()),
//  draw(known): its times as they are now; known false: too long since it was read to say}
function nowPlayingView(list) {
  let lines = [], readAt = 0;
  const rows = new Map(), none = Object.assign(document.createElement("div"), {className: "np-none", textContent: "No clip is running"});
  const put = (el, text) => { if (el.textContent !== text) el.textContent = text; };
  list.classList.add("np-list");
  function row(id) {
    if (rows.has(id)) return rows.get(id);
    const make = (tag, name, parent) => parent.appendChild(Object.assign(document.createElement(tag), {className: name}));
    const el = Object.assign(document.createElement("div"), {className: "np-line"});
    const r = {el, name: make("div", "np-name", el), where: make("div", "np-where", el), state: make("div", "np-state", el)};
    const times = make("div", "np-times", el);
    r.remaining = make("span", "np-remaining", times);
    r.total = make("span", "np-total", times);
    r.last = make("span", "np-last", times);
    r.part = make("div", "np-bar", el).appendChild(document.createElement("span"));
    r.remaining.title = "Time remaining";
    rows.set(id, r);
    return r;
  }
  function draw(known = true) {
    const ahead = (performance.now() - readAt) / 1000;
    for (const line of lines) {
      const r = row(line.id), left = nowPlayingLeft(line, ahead), last = known ? nowPlayingLast(line, left) : 0;
      put(r.remaining, known ? nowPlayingTime(left) : "–:––");
      put(r.last, last ? `LAST ${last}` : "");
      const name = `np-line${line.on_air ? "" : " off"}${line.state === "playing" ? "" : " still"}${last ? " last" + last : ""}`;
      if (r.el.className !== name) r.el.className = name;
      const width = `${(line.total > 0 && known ? 100 * Math.min(1, Math.max(0, 1 - left / line.total)) : 0).toFixed(1)}%`;
      if (r.part.style.width !== width) r.part.style.width = width;
    }
  }
  function take(answer, when) {
    lines = answer.lines;
    readAt = when - answer.age * 1000;
    for (const line of lines) {
      const r = row(line.id);
      put(r.name, line.name);
      put(r.where, line.where.join(" · "));
      put(r.state, [line.on_air ? "" : "Off air", NOW_PLAYING_STATES[line.state], NOW_PLAYING_LOOPS[line.loop],
                    line.backwards && line.loop !== "ping_pong" ? "Backwards" : ""].filter(Boolean).join(" · "));
      put(r.total, `Total ${nowPlayingTime(line.total)}`);
      if (r.name.title !== line.file) r.name.title = line.file;
    }
    for (const id of [...rows.keys()]) if (!lines.some(l => l.id === id)) rows.delete(id);
    const shown = lines.length ? lines.map(l => rows.get(l.id).el) : [none];
    if (shown.length !== list.children.length || shown.some((el, i) => list.children[i] !== el)) list.replaceChildren(...shown);
    draw();
  }
  return {take, draw};
}
