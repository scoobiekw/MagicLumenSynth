// ------------------------------------------------------------ Lua's ways, for the ports
function tonum(v) {                 // Lua's tonumber: a number, or null (nil)
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "boolean" || v === null || v === undefined) return null;
  const s = String(v).trim();
  if (s === "") return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}
function tostr(v) {                 // Lua's tostring (5.1: 3.0 is "3")
  if (v === null || v === undefined) return "nil";
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}
const lower = s => String(s).replace(/[A-Z]/g, c => c.toLowerCase());   // Lua's string.lower: A-Z alone
const upper = s => String(s).replace(/[a-z]/g, c => c.toUpperCase());
const words = s => String(s || "").split(/\s+/).filter(Boolean);          // gmatch "%S+"
const split = s => String(s || "").split("|").filter(Boolean);            // gmatch "[^|]+"
const lines = s => String(s || "").split("\n").filter(Boolean);           // gmatch "[^\n]+"
const round = v => Math.floor(v + 0.5);
function Color(r, g, b, a) { return {r: +r, g: +g, b: +b, a: a === undefined ? 1 : +a}; }
const param = (text, re, fallback) => { const m = re.exec(text); return m ? m[1] : fallback; };
