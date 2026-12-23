fit();
if (!/[?&]offline\b/.test(location.search)) connect();
window.__lumen.layout = layout; window.__lumen.heard = heard;
window.__lumen.sockets = () => sockets;
window.__lumen.sent = () => queue.slice();
window.__lumen.page = PAGE;
