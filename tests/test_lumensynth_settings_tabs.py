"""File > Settings in tabs (scoobiekw/MagicLumenSynth#494): each section in exactly one tab
(settingsTabs), the tab opened last kept in this browser, a section's name opening its tab
(File > Settings > Clock sources), and the tabs buttons, so the keyboard reaches and opens them.

The page's own settingsDialog runs here under Node (skipped where there is none), on a few DOM
stand-ins, with the host's own /api/settings."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import touchosc_palette  # noqa: E402
from lumensynth.app import App as InProcess  # noqa: E402

SECTIONS = ["Ports", "OSC feedback goes to", "OSC addresses", "Clock sources", "Pulse", "Frame rate", "Quality", "Thumbnails", "Full Screen", "Blackout", "Keys",
            "History memory", "Shaders folder", "Color palette",
            "Serve to TouchOSC", "Web controller", "Now playing page"]
# every field the dialog had before its tabs, by id
FIELDS = ["port_http", "port_osc", "port_feedback", "port_rtpmidi", "port_oscquery", "port_controller", "feedbackTargets", "sources",
          "frameRate", "headroom", "quality", "thumbsOnAir", "spareFrame", "oldOscNames", "blackoutBeats", "settingsKeys", "historyBudget", "shadersFolder",
          "toscPalette", "tosc_layers1", "tosc_layers13", "tosc_slots10", "tosc_master", "tosc_perform", "tosc_setup",
          "toscRig", "toscServe", "toscServePort", "toscServeNow", "controllerOn", "controllerNow", "controllerNewCode",
          "nowPlayingOn", "nowPlayingPort", "nowPlayingNow", "nowPlayingNewCode",
          "pulseOn", "pulseHost", "pulsePort", "pulse_tap", "pulse_half", "pulse_double", "pulse_resync"]

DOM = """
class ClassList { constructor() { this.s = new Set(); } add(c) { this.s.add(c); } remove(c) { this.s.delete(c); }
  toggle(c, on) { (on === undefined ? !this.s.has(c) : on) ? this.s.add(c) : this.s.delete(c); } contains(c) { return this.s.has(c); } }
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.dataset = {};
                     this.style = {}; this.classList = new ClassList(); this.textContent = ""; this.hidden = false; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  append(...kids) { for (const k of kids) this.children.push(typeof k === "string" ? {text: k} : k); }
  insertRow() { const r = new El("tr"); this.append(r); return r; }
  insertCell() { const c = new El("td"); this.append(c); return c; }
  all() { return [this].concat(...this.children.filter(c => c instanceof El).map(c => c.all())); }
}
class Option extends El { constructor(text, value) { super("option"); this.textContent = text; this.value = value; } }
const document = {createElement: t => new El(t)};
const store = {};
const localStorage = {getItem: k => k in store ? store[k] : null, setItem: (k, v) => { store[k] = String(v); }};
let STATE = null, shown = null, posted = null, answer = {ok: true};
const api = async (url, body) => { if (body) { posted = body; if (answer instanceof Error) throw answer; return answer; } return ST; };
const dialog = (title, body, actions) => { shown = {title, body, actions}; };
const clockSources = () => Object.assign(new El("ul"), {id: "sources"});
const pathField = (id, pick, placeholder, value) => {
  const input = Object.assign(new El("input"), {id, value}), span = new El("span");
  span.append(input); return {input, span};
};
const samePath = (a, b) => a === b, keysPage = () => {}, shaderFolderDialog = () => {};
const $ = () => ({close() {}});
"""

# what the tests ask of a dialog shown: its tabs, the open one, and each panel's sections and fields
REPORT = """
const report = () => {
  const box = shown.body, bar = box.children[0], panels = box.children.filter(c => c.className === "settings-panel");
  return {
    title: shown.title, error: box.children[box.children.length - 1].textContent,
    tabs: bar.children.map(b => ({name: b.textContent, tag: b.tagName, current: b.attrs["aria-current"],
                                  active: b.classList.contains("active")})),
    panels: panels.map(p => ({tab: p.dataset.tab, hidden: p.hidden,
      sections: p.all().filter(e => e.tagName === "H3").map(e => e.textContent),
      fields: p.all().map(e => e.id).filter(Boolean)})),
    outside: box.children.filter(c => !panels.includes(c) && c !== bar).map(c => c.id),
    kept: store["lumensynth.settings.tab"] || null,
  };
};
const click = name => shown.body.children[0].children.find(b => b.textContent === name).onclick();
const out = [];
"""


def settings_state(tmp_path):
    st = InProcess(str(tmp_path), None, draw=False, advertise=False).settings_state()
    st["shaders_folder"] = {"default": "C:/Shaders", "path": "C:/Shaders"}      # a host's: the section shows
    return st


def run(tmp_path, steps):
    """Runs the page's settingsDialog under Node; `steps` is JS (async) that pushes onto `out`."""
    text = page()
    dialog_code = text[text.index("  async function settingsDialog("):text.index("  // File > Settings > Keys (#454")]
    script = (DOM + f"const ST = {json.dumps(settings_state(tmp_path))};\n" + page_code("settingsTabs", "settingsTabAt")
              + "\n" + dialog_code + REPORT + "(async () => {\n" + steps + "\nconsole.log(JSON.stringify(out));\n})();")
    return node(script)


def test_every_section_and_field_is_in_exactly_one_tab(tmp_path):
    [r] = run(tmp_path, "await settingsDialog(); out.push(report());")
    assert [t["name"] for t in r["tabs"]] == ["Connections", "Rendering", "Performing", "Files and memory", "TouchOSC",
                                              "Web controller", "Now playing page"]
    assert [p["tab"] for p in r["panels"]] == [t["name"] for t in r["tabs"]]
    found = [s for p in r["panels"] for s in p["sections"]]
    assert sorted(found) == sorted(SECTIONS)                    # each once: none lost, none twice
    assert {p["tab"]: p["sections"] for p in r["panels"]} == {
        "Connections": ["Ports", "OSC feedback goes to", "OSC addresses", "Clock sources", "Pulse"], "Rendering": ["Frame rate", "Quality", "Thumbnails", "Full Screen"],
        "Performing": ["Blackout", "Keys"], "Files and memory": ["History memory", "Shaders folder"],
        "TouchOSC": ["Color palette", "Serve to TouchOSC"], "Web controller": ["Web controller"],
        "Now playing page": ["Now playing page"]}
    fields = [f for p in r["panels"] for f in p["fields"]]
    for f in FIELDS:
        assert fields.count(f) == 1, f
    assert r["outside"] == ["settingsError"]                    # the error is under the tabs, seen from each


def test_the_first_tab_opens_first_and_a_tab_clicked_is_kept_for_next_time(tmp_path):
    first, clicked, again = run(tmp_path, """
await settingsDialog(); out.push(report());
click("Rendering"); out.push(report());
await settingsDialog(); out.push(report());""")
    shown = lambda r: [p["tab"] for p in r["panels"] if not p["hidden"]]       # noqa: E731
    assert shown(first) == ["Connections"] and first["tabs"][0]["active"] and first["tabs"][0]["current"] == "true"
    assert shown(clicked) == ["Rendering"] and clicked["kept"] == "Rendering"
    assert [t["current"] for t in clicked["tabs"]] == ["false", "true", "false", "false", "false", "false", "false"]
    assert shown(again) == ["Rendering"]


def test_opening_at_a_section_opens_its_tab(tmp_path):
    clock, keys_, stale = run(tmp_path, """
await settingsDialog(); click("Files and memory");
await settingsDialog("Clock sources"); out.push(report());
await settingsDialog("Keys"); out.push(report());
localStorage.setItem("lumensynth.settings.tab", "Gone"); await settingsDialog(); out.push(report());""")
    shown = lambda r: [p["tab"] for p in r["panels"] if not p["hidden"]]       # noqa: E731
    assert shown(clock) == ["Connections"] and clock["kept"] == "Connections"
    assert shown(keys_) == ["Performing"]
    assert shown(stale) == ["Connections"]                     # a tab no longer there: the first


def test_the_tabs_are_buttons_the_keyboard_reaches(tmp_path):
    # a <button> takes Tab's focus and Enter or Space clicks it: no key handling of the page's own,
    # and no tab roles, whose arrow keys it would then owe
    [r] = run(tmp_path, "await settingsDialog(); out.push(report());")
    assert all(t["tag"] == "BUTTON" for t in r["tabs"])
    text = page()
    code = text[text.index("  async function settingsDialog("):text.index("  // File > Settings > Keys (#454")]
    assert "keydown" not in code and "tabIndex" not in code and '"tablist"' not in code


def test_a_refused_save_opens_the_tab_of_the_setting_at_fault(tmp_path):
    ports, rate = run(tmp_path, """
await settingsDialog(); click("Performing");
answer = {ok: false, error: "different ports, please", field: "ports"};
await shown.actions.find(a => a[0] === "Save")[1](); out.push(report());
click("Files and memory"); answer = {ok: false, error: "no such rate", field: "frame_rate"};
await shown.actions.find(a => a[0] === "Save")[1](); out.push(report());""")
    shown = lambda r: [p["tab"] for p in r["panels"] if not p["hidden"]]       # noqa: E731
    assert shown(ports) == ["Connections"] and ports["error"] == "different ports, please"
    assert shown(rate) == ["Rendering"]


def test_a_section_no_tab_lists_is_refused_not_put_in_the_first(tmp_path):
    text = page()
    code = text[text.index("  async function settingsDialog("):text.index("  // File > Settings > Keys (#454")]
    code = code.replace('section("Quality", ', 'section("Recording", ', 1)
    script = (DOM + f"const ST = {json.dumps(settings_state(tmp_path))};\n" + page_code("settingsTabs", "settingsTabAt")
              + "\n" + code + "settingsDialog().then(() => console.log('null'), e => console.log(JSON.stringify(e.message)));")
    assert "Recording" in node(script)


def test_save_sends_every_setting_whichever_tab_is_open(tmp_path):
    [sent] = run(tmp_path, """
await settingsDialog(); click("Performing");
await shown.actions.find(a => a[0] === "Save")[1](); out.push(posted);""")
    assert set(sent) == {"ports", "frame_rate", "history", "quality", "thumbnails", "full_screen", "osc_names", "blackout", "pulse", "touchosc",
                         "controller", "now_playing"}
    assert set(sent["ports"]) == {"http", "osc", "feedback", "rtpmidi", "oscquery", "controller"}
    assert sent["controller"] == {"on": False} and sent["now_playing"] == {"on": False, "port": 9111}


def test_the_master_clocks_source_line_leads_to_clock_sources():
    # a button (so the keyboard reaches it too) beside the leader, set up with the clock's others
    text = page()
    pane = text[text.index('<div class="clock-source"'):text.index('<label>Beats per bar')]
    assert '<button class="small" id="clockOrder"' in pane
    assert '$("clockOrder").onclick = () => menubar.settings("Clock sources");' in text
    assert "return {start, refresh, popup, dialog, editShaderCode, runAction, settings: settingsDialog};" in text


# --- File > Settings > TouchOSC: the exported layout's colours (#568, touchosc_palette.py)

def palette_run(tmp_path, steps, kept=None):
    """run(), with `kept` the palette the host keeps (settings.read_touchosc's)."""
    text = page()
    code = text[text.index("  async function settingsDialog("):text.index("  // File > Settings > Keys (#454")]
    st = settings_state(tmp_path)
    st["touchosc"] = {**st["touchosc"], "palette": kept or {}}
    script = (DOM + f"const ST = {json.dumps(st)};\n" + page_code("settingsTabs", "settingsTabAt")
              + "\n" + code + REPORT + "const sw = id => shown.body.all().find(e => e.id === id);\n"
              + "(async () => {\n" + steps + "\nconsole.log(JSON.stringify(out));\n})();")
    return node(script)


def test_the_palette_shows_the_rigs_colours_and_those_kept_and_saves_them_all(tmp_path):
    rig = touchosc_palette.rig()
    shown, sent = palette_run(tmp_path, """
await settingsDialog("Colour palette");
out.push([sw("tosc_layers1").value, sw("tosc_layers2").value, sw("tosc_slots10").value, sw("tosc_setup").value]);
sw("tosc_layers2").value = "#123456";
await shown.actions.find(a => a[0] === "Save")[1](); out.push(posted.touchosc);""",
        {"layers": ["#ff00ff"] + [None] * 12, "setup": "#000000"})
    assert shown == ["#ff00ff", rig["layers"][1], rig["slots"][9], "#000000"]   # null in a kept list: the rig's
    assert sent["palette"] == {**rig, "layers": ["#ff00ff", "#123456"] + rig["layers"][2:], "setup": "#000000"}


def test_the_rigs_colours_button_and_reset_put_the_rigs_back(tmp_path):
    rig = touchosc_palette.rig()
    by_button, by_reset = palette_run(tmp_path, """
await settingsDialog("Colour palette"); sw("tosc_master").value = "#010203"; sw("toscRig").onclick();
await shown.actions.find(a => a[0] === "Save")[1](); out.push(posted.touchosc);
await settingsDialog("Colour palette"); sw("tosc_perform").value = "#010203";
shown.actions.find(a => a[0] === "Reset to defaults")[1](); await shown.actions.find(a => a[0] === "Save")[1]();
out.push(posted.touchosc);""")
    assert by_button == by_reset == {"palette": rig, "serve": {"on": False, "port": 6667}}


# --- File > Settings > TouchOSC: serving the layout to TouchOSC (#583, touchosc_serve.py)

def serve_run(tmp_path, steps, serving):
    text = page()
    code = text[text.index("  async function settingsDialog("):text.index("  // File > Settings > Keys (#454")]
    st = settings_state(tmp_path)
    st["touchosc_serving"] = serving
    script = (DOM + f"const ST = {json.dumps(st)};\n" + page_code("settingsTabs", "settingsTabAt")
              + "\n" + code + REPORT + "const el = id => shown.body.all().find(e => e.id === id);\n"
              + "(async () => {\n" + steps + "\nconsole.log(JSON.stringify(out));\n})();")
    return node(script)


def test_serving_says_what_it_does_now_and_saves_on_and_the_port(tmp_path):
    said, sent, reset = serve_run(tmp_path, """
await settingsDialog("Serve to TouchOSC");
out.push(el("toscServeNow").textContent);
el("toscServe").checked = true; el("toscServePort").value = "7000";
await shown.actions.find(a => a[0] === "Save")[1](); out.push(posted.touchosc.serve);
await settingsDialog(); shown.actions.find(a => a[0] === "Reset to defaults")[1](); out.push([el("toscServe").checked, el("toscServePort").value]);""",
        {"running": True, "port": 6667, "error": "", "clients": ["10.0.0.9:50000"]})
    assert said == "Serving on port 6667, to 10.0.0.9:50000."
    assert sent == {"on": True, "port": "7000"}
    assert reset == [False, 6667]
    [error] = serve_run(tmp_path, 'await settingsDialog(); out.push(el("toscServeNow").textContent);',
                        {"running": False, "port": None, "error": "Can't serve the TouchOSC layout on TCP 6667: taken",
                         "clients": []})
    assert error.startswith("Can't serve")


def test_a_port_another_program_has_says_so_in_its_row_of_the_ports(tmp_path):
    # tcp_port.py: the web controller and OSCQuery refuse a port another program has on this computer
    why = "Can't serve OSCQuery on TCP 9109: another program on this computer has that port"
    fine, said, other = serve_run(tmp_path, """
await settingsDialog("Ports");
out.push(el("port_oscquery_error") || null);
ST.not_serving = {oscquery: %s};
await settingsDialog("Ports");
out.push(el("port_oscquery_error").textContent, el("port_controller_error") || null);""" % json.dumps(why), None)
    assert fine is None and other is None                       # nothing said of a port it serves on
    assert said == why + ". Give it another port here."


# --- File > Settings > Web controller (#684, web_controller.py)

def test_allow_editing_shows_off_once_it_went_off_by_itself(tmp_path):
    # scoobiekw/MagicLumenSynth#844: with the dialog left open
    off, before, after = serve_run(tmp_path, """
let look = null, stopped = 0;
globalThis.setInterval = f => { look = f; return 1; }; globalThis.clearInterval = () => { stopped++; look = null; };
const said = () => ({ticked: el("controllerEditing").checked, looks: !!look});
await settingsDialog("Web controller"); out.push(said());
el("controllerEditing").closest = () => shown;
answer = {ok: true, controller: {on: false, code: "ABCD", editing: true}, controller_serving: null};
el("controllerEditing").checked = true; await el("controllerEditing").onchange();
ST.controller = {on: false, code: "ABCD", editing: true}; await look(); out.push(said());
ST.controller = {on: false, code: "ABCD", editing: false}; await look(); out.push(said());""", None)
    assert off == {"ticked": False, "looks": False}         # nothing to go off: not asked
    assert before == {"ticked": True, "looks": True}
    assert after == {"ticked": False, "looks": False}


def test_ticking_the_web_controller_serves_at_once_and_draws_its_qr_code(tmp_path):
    ticked, unticked, refused, lost, new = serve_run(tmp_path, """
const now = () => ({qr: (el("controllerQr") || {}).innerHTML || null, url: (el("controllerUrl") || {}).textContent || null,
                    on: el("controllerOn").checked, busy: !!el("controllerOn").disabled, error: el("settingsError").textContent, posted});
// the stand-in keeps an element's children when its text is set; a browser drops them
const tick = async on => { el("controllerNow").children = []; el("controllerOn").checked = on; await el("controllerOn").onchange(); };
await settingsDialog("Web controller");
answer = {ok: true, controller: {on: true, code: "ABCD"}, controller_serving:
  {running: true, port: 9110, error: "", urls: ["http://10.0.0.2:9110/?k=ABCD"], clients: [], qrs: ["<svg>QR</svg>"]}};
await tick(true); out.push(now());
answer = {ok: true, controller: {on: false, code: "ABCD"}, controller_serving:
  {running: false, port: null, error: "", urls: [], clients: [], qrs: []}};
await tick(false); out.push(now());
answer = {ok: false, error: "couldn't keep the settings: disk full"};
await tick(true); out.push(now());
answer = new Error("Failed to fetch");
await tick(true); out.push(now());
answer = {ok: true, controller: {on: false, code: "WXYZ"}, controller_serving: {running: false, error: "", urls: [], clients: [], qrs: []}};
el("controllerNow").children = [];
const pending = el("controllerNewCode").onclick(), locked = el("controllerOn").disabled && el("controllerNewCode").disabled;
await pending; out.push({...now(), locked, says: el("controllerNow").children[0].textContent});""", None)
    assert ticked["qr"] == "<svg>QR</svg>" and ticked["url"] == "http://10.0.0.2:9110/?k=ABCD"
    assert ticked["on"] and not ticked["busy"] and ticked["posted"] == {"controller": {"on": True}}  # nothing else is saved
    assert unticked["qr"] is None and unticked["posted"] == {"controller": {"on": False}}
    assert refused["error"] == "couldn't keep the settings: disk full" and refused["on"] is False   # as it still is
    assert "Failed to fetch" in lost["error"] and lost["on"] is False and not lost["busy"]          # never left greyed out
    assert new["locked"] and not new["busy"] and new["error"] == "" and "WXYZ" in new["says"]        # one change at a time


def test_the_now_playing_page_shows_each_stage_timers_own_qr_code_under_its_name(tmp_path):
    (seen,) = serve_run(tmp_path, """
ST.now_playing_serving = {running: true, port: 9111, error: "", viewers: 0, urls: ["http://10.0.0.2/?k=A"], qrs: ["<svg>page</svg>"],
  timers: [{name: "Doors", urls: ["http://10.0.0.2/timer?k=A&of=c1"], qrs: ["<svg>doors</svg>"]},
           {name: "Midnight", urls: ["http://10.0.0.2/timer?k=A&of=c2"], qrs: ["<svg>midnight</svg>"]}]};
await settingsDialog("Now playing page");
out.push({page: el("nowPlayingQr").innerHTML, timers: [0, 1].map(k => el(`stageTimer${k}Qr`).innerHTML),
          url: el("stageTimer1Url").textContent, names: el("nowPlayingNow").children.filter(c => c.tagName === "H4").map(c => c.textContent)});""", None)
    assert seen == {"page": "<svg>page</svg>", "timers": ["<svg>doors</svg>", "<svg>midnight</svg>"],
                    "url": "http://10.0.0.2/timer?k=A&of=c2", "names": ["Stage timer: Doors", "Stage timer: Midnight"]}


def test_a_link_or_its_button_clicked_shows_its_own_qr_code(tmp_path):
    first, clicked, back = serve_run(tmp_path, """
ST.controller_serving = {running: true, port: 9110, error: "", clients: [], urls: ["http://172.16.0.5", "http://10.0.0.2"],
                         qrs: ["<svg>wired</svg>", "<svg>wifi</svg>"]};
await settingsDialog("Web controller");
const links = el("controllerNow").all().filter(e => e.className === "selectable");
const marks = () => el("controllerNow").children.filter(c => c.tagName === "P" && c.children.length).map(p => p.children[2].textContent);
const now = () => ({qr: el("controllerQr").innerHTML, marks: marks()});
out.push(now());
links[1].onclick(); out.push(now());
el("controllerNow").all().filter(e => e.tagName === "BUTTON")[0].onclick(); out.push(now());""", None)
    assert first == {"qr": "<svg>wired</svg>", "marks": ["QR code shown", "Show QR code"]}
    assert clicked == {"qr": "<svg>wifi</svg>", "marks": ["Show QR code", "QR code shown"]}
    assert back == first
