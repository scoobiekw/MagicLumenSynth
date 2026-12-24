const QUIET = 350;                  // ms: the host's echo of a value this page just sent is not shown (TouchOSC gets none)
const SYNC = "/lumensynth/sync";
const $ = id => document.getElementById(id);
if (navigator.standalone) document.documentElement.style.setProperty("--bar", "28px");     // older iPadOS: no display-mode query
const CODE = new URLSearchParams(location.search).get("k") || "";
const SEAT = new URLSearchParams(location.search).get("host");     // a window on the computer the app runs on: "1" the layout editor's, "play" the Controller window, which only plays; null: any other page
const HOST = SEAT !== null && SEAT !== "play";
if (HOST) document.documentElement.classList.add("host");
const getMillis = () => performance.now();
