fit();
if (!/[?&]offline\b/.test(location.search)) connect();
// F11 and Esc in one of the app's own windows: Fullscreen, every window together, and back (window.PageApi)
addEventListener("keydown", e => {
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api.fullscreen || e.repeat || e.defaultPrevented) return;
  if (e.key === "F11") { e.preventDefault(); api.fullscreen(); }
  else if (e.key === "Escape" && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName || "")) api.leave_fullscreen();
});
window.__lumen.layout = layout; window.__lumen.heard = heard;
window.__lumen.sockets = () => sockets;
window.__lumen.sent = () => queue.slice();
window.__lumen.page = PAGE;
