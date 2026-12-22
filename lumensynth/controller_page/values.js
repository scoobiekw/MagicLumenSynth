// ------------------------------------------------------------ the host's values, to the controls that listen
function receive(address, args) {
  const nodes = listeners.get(lower(address));
  if (!nodes) return;
  const key = lower(address);
  const message = [address, args.map(v => ({type: typeof v === "string" ? "s" : "f", value: v}))];
  for (const node of nodes) {
    const ms = node.messages.OSC.filter(m => m.enabled && m.receive && lower(m.address) === key);
    if (!ms.length) continue;
    if (node.env && node.env.onReceiveOSC && node.env.onReceiveOSC(message) === true) continue;
    for (const m of ms) m.args.forEach((p, i) => {
      if (p[0] !== PARTIAL_VALUE || i >= args.length) return;
      const v = args[i];
      if (p[1] === CONVERSION_STRING) node.set(p[2], tostr(v), "osc");
      else if (tonum(v) !== null) node.set(p[2], p[4] === p[3] ? 0 : (tonum(v) - p[3]) / (p[4] - p[3]), "osc");
    });
  }
}
