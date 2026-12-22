const QUIET = 350;                  // ms: the host's echo of a value this page just sent is not shown (TouchOSC gets none)
const SYNC = "/lumensynth/sync";
const $ = id => document.getElementById(id);
if (navigator.standalone) document.documentElement.style.setProperty("--bar", "28px");     // older iPadOS: no display-mode query
const CODE = new URLSearchParams(location.search).get("k") || "";
const getMillis = () => performance.now();
