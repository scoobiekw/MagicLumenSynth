"""The page's redraw on a big patch (scoobiekw/MagicLumenSynth#579): the Performance instrument (about
100 instances, 1,500 parameters, 13,000 MIDI learn buttons) made every poll rewrite the page, a second
a poll, and froze the node graph's zoom; no test saw it. This one opens that patch in the page, in a
headless Edge or Chrome, and counts what a redraw of an unchanged state writes, how big the page
is and whether render reads layout (#580): counts, not times, so it fails only when the page does
more. tools/page_profile.py measures the same way (tools/page_probe.py), with the times. On the
same patch, every node graph box can be reached (#635) and the find box finds one inside a Group (#670). Skips without Edge or Chrome."""
import os
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth.app import App  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "performance_instrument.json")

# A redraw of an unchanged state writes about 45 times since #580 (an unchanged instance isn't drawn
# at all; the rest is the clock, the frame rate and the like, which do change); about 55 after its
# first part (the tally, trigger and bus buttons, groups and rows shown, readouts skipped unchanged
# writes); about 1,100 after #579 (the rows, labels and MIDI buttons); before it, every button, row
# and label: tens of thousands.
MAX_WRITES = 100
# About 9,000 elements since #580: a card builds its body only while it is near the screen, and a
# modulator its panel when first opened. Before, about 238,000, 167,000 of them closed modulator panels.
MAX_ELEMENTS = 30_000

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# On the Linux CI job's software GL (Mesa llvmpipe, serial, 4 cores) the 104-instance patch reached the
# page in one run and not within the settle time in the next: the counts are checked on Windows, which
# has a GPU, and are the same on any platform, since they count the page's writes, not its time.
on_windows = pytest.mark.skipif(sys.platform != "win32",
                                reason="the page redraw counts are checked on Windows: on software GL the "
                                       "104-instance patch doesn't reliably reach the page in time")


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# The patch's 104 instances share the runner's GPU with the other tests' workers: few frames, and a
# browser without the GPU, since the counts need neither.
@pytest.fixture(scope="module")
def app(tmp_path_factory):
    check_context(330)
    folder = str(tmp_path_factory.mktemp("settings"))
    before = os.environ.get("LUMENSYNTH_CONFIG_DIR")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
    a = App(folder, (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=5, advertise=False)
    a.start()
    try:
        opened = a.open_patch_file(PATCH)
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


@needs_browser
@on_windows
def test_an_unchanged_redraw_of_the_performance_instrument_writes_almost_nothing(app):
    instances = len(app.state()["instances"])
    assert instances > 90, "the Performance instrument is the big patch this checks"
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        got = page_probe.redraw(page)
        reads = page_probe.layout_reads(page)

    assert got["writes"] < MAX_WRITES, f"a redraw of an unchanged state wrote {got['writes']} times"
    assert got["elements"] < MAX_ELEMENTS, f"the page has {got['elements']} elements"
    # A layout read inside render, after its writes, restyled the whole page there and then, ~12 ms
    # a poll (#580): a panel asks whether it's on screen in afterLayout, after render.
    assert reads["reads"] == 0, f"render read layout {reads['reads']} times: {reads['where'][:5]}"


COMMENTS = ("(() => { const w = document.createTreeWalker(document, NodeFilter.SHOW_COMMENT); let n = 0;"
            " while (w.nextNode()) if (w.currentNode.data === 'MIDI learn') n++; return n; })()")


def reload_hidden(page, instances):
    """Hide MIDI learn (View > MIDI Learn buttons, kept in the page's localStorage) and load the
    page again, as it starts after a performer hid it."""
    page.evaluate("localStorage.setItem(MIDI_LEARN_KEY, 'off'); setTimeout(() => location.reload(), 50); 1")
    time.sleep(1.0)
    end = time.monotonic() + 60
    while True:                          # the page reloading: no context to evaluate in for a moment
        try:
            if page.evaluate("typeof midiLearnShown === 'function' && !midiLearnShown()"):
                break
        except page_probe.ProbeError:
            pass
        assert time.monotonic() < end, "the page didn't load again"
        time.sleep(0.25)
    return page_probe.settle(page, instances)


def pin_all(page):
    """Every card of the Parameters pane pinned, so all stand open under each other: with none
    pinned, only the selected box's does (test_lumensynth_page_parameters.py)."""
    page.evaluate("localStorage.setItem(PINS_KEY, JSON.stringify(Object.keys(updaters))); foldCards(STATE); 1")
    time.sleep(0.5)


# The Parameters pane scrolled to its end ("end") or its top ("top"), and a moment for its cards to
# build or park (cards, #580: an IntersectionObserver's callback, after the next frame).
def scroll(page, to):
    page.evaluate("(() => { const b = $('instances').closest('.tile-body');"
                  f" b.scrollTop = {'b.scrollHeight' if to == 'end' else 0}; return b.scrollTop; }})()")
    time.sleep(0.75)


CARD = """(id => { const u = updaters[id];
  const w = document.createTreeWalker(u.parked || u.box, NodeFilter.SHOW_COMMENT); let slots = 0;
  while (w.nextNode()) if (w.currentNode.learn) slots++;
  return {built: u.built, parked: !!u.parked, slots, buttons: (u.parked || u.box).querySelectorAll("span.midi").length,
          height: u.box.offsetHeight};
})"""
LIVE = "Object.values(updaters).filter(u => u.built && !u.parked).map(u => u.id)"
# The first instance with a float row to set: [instance id, parameter id, its range].
PICK = """(() => { for (const i of STATE.instances) {
  const p = i.params.find(p => p.type === 'float' && !p.hidden && !p.shown_by);
  if (p && !(i.layers || i.matrix || isBusRouter(i))) return [i.id, p.id, p.range]; } })()"""


def reveal(page, iid):
    """The Parameters pane scrolled to instance iid's card, and a moment for it to build."""
    page.evaluate(f"updaters[{iid!r}].box.scrollIntoView({{block: 'start'}}); 1")
    time.sleep(0.75)


@needs_browser
@on_windows
def test_with_midi_learn_hidden_the_page_builds_no_learn_buttons_until_it_shows(app):
    # #580: the Performance instrument's page had about 13,000 learn buttons (3 elements each)
    # built and hidden by CSS; hidden, it builds none, and showing learn builds them in place. Only
    # the cards near the screen are built (cards), so these are the buttons of those, the Groups'
    # panels and the Perform pane; a card parked meanwhile builds its own when it comes back.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        pin_all(page)
        shown = page.evaluate("document.querySelectorAll('span.midi').length")
        reload_hidden(page, instances)
        assert page.evaluate("document.querySelectorAll('span.midi, span.midi button').length") == 0
        first = page.evaluate(LIVE)[0]
        scroll(page, "end")                         # the first card parks, its learn slots with it
        away = page.evaluate(f"{CARD}({first!r})")
        slots = page.evaluate(COMMENTS)
        page.evaluate("showMidiLearn(true); 1")
        built = page.evaluate("document.querySelectorAll('span.midi').length")
        left = page.evaluate(COMMENTS)
        scroll(page, "top")
        back = page.evaluate(f"{CARD}({first!r})")
    assert shown > 100, f"the page had {shown} learn buttons: is it still the big patch?"
    assert slots > 100 and built >= slots and left == 0, (shown, slots, built, left)
    assert away["parked"] and away["slots"] > 0 and away["buttons"] == 0, away
    assert not back["parked"] and back["slots"] == 0 and back["buttons"] == away["slots"], (away, back)


@needs_browser
@on_windows
def test_escape_leaves_fullscreen_only_when_nothing_on_the_page_wants_it(app):
    press = """(at => { window.left = 0; at.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", code: "Escape", bubbles: true, cancelable: true}));
                       return window.left; })"""
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(app.state()["instances"]))
        page.evaluate("window.left = 0; window.pywebview = {api: {leave_fullscreen: () => { window.left++; }}}; 1")
        assert page.evaluate(f"{press}(document.body)") == 1
        assert page.evaluate(f"{press}(document.body.appendChild(document.createElement('input')))") == 0
        page.evaluate("document.body.appendChild(Object.assign(document.createElement('ul'), {className: 'menu', id: 'amenu'})); 1")
        assert page.evaluate(f"{press}(document.body)") == 0
        assert page.evaluate(f"(document.getElementById('amenu').remove(), {press}(document.body))") == 1


@needs_browser
@on_windows
def test_only_the_cards_near_the_screen_have_their_bodies_built(app):
    # #580: the 104 cards' bodies were about 67,000 elements, restyled with every change to the
    # page. A card builds its body near the screen, parks it whole when it leaves (kept as it was),
    # keeps its height meanwhile, and is drawn in full when it comes back.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        assert page.evaluate(LIVE) == [], "with no box picked, the list's lines have no bodies"
        pin_all(page)
        live = page.evaluate(LIVE)
        first, pid, full = page.evaluate(PICK)
        reveal(page, first)
        assert first in page.evaluate(LIVE)
        before = page.evaluate(f"{CARD}({first!r})")
        page.evaluate(f"updaters[{first!r}].box.lastChild.__kept = 1")
        scroll(page, "end")
        at_end = page.evaluate(LIVE)
        away = page.evaluate(f"{CARD}({first!r})")
        last = page.evaluate("Object.keys(updaters).at(-1)")
        reveal(page, last)
        at_last = page.evaluate(LIVE)
        # a value set while it was parked shows once it is back
        want = full[0] + (full[1] - full[0]) * 0.37
        page.evaluate(f"send(paramAddress({first!r}, {pid!r}), {want}).then(() => 1)")
        time.sleep(0.5)
        reveal(page, first)
        back = page.evaluate(f"{CARD}({first!r})")
        kept = page.evaluate(f"updaters[{first!r}].box.lastChild.__kept === 1")
        shows = page.evaluate(f"""(() => {{ const row = updaters[{first!r}].rowEls[{pid!r}];
          return [row.querySelector('input[type=number]').value, fmt(STATE.instances.find(i => i.id === {first!r})
            .params.find(p => p.id === {pid!r}).value)]; }})()""")
    assert 0 < len(live) < 20, f"{len(live)} cards built at the top of the pane"
    assert first not in at_end and first not in at_last and last in at_last, (first, live, at_end, at_last)
    assert away["parked"] and abs(away["height"] - before["height"]) <= 1, (before, away)
    assert not back["parked"] and kept, "the card's body is put back as it was, not built again"
    assert shows[0] == shows[1], f"its row shows {shows[0]}, the host has {shows[1]}"


@needs_browser
@on_windows
def test_a_modulator_builds_its_panel_when_first_opened_and_a_change_reaches_an_unchanged_page(app):
    # #580: every closed modulator panel was built (167,000 elements on this patch). And an
    # unchanged instance isn't drawn each poll, so a change made elsewhere must still show.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        pin_all(page)
        panels = page.evaluate("document.querySelectorAll('.modpanel').length")
        first, pid, rng = page.evaluate(PICK)
        reveal(page, first)
        opened = page.evaluate("""(() => {
          const b = document.querySelector('#instances .box.instance:not(.parked) .param button.mod');
          b.click();
          const row = b.closest('.param'), panel = row.querySelector('.modpanel');
          return {panels: document.querySelectorAll('.modpanel').length, shown: !!panel && !panel.hidden,
                  beforeRange: !row.querySelector('.rangepanel') || panel.nextElementSibling === row.querySelector('.rangepanel')};
        })()""")
        want = rng[0] + (rng[1] - rng[0]) * 0.61
        page.evaluate(f"send(paramAddress({first!r}, {pid!r}), {want}).then(() => 1)")     # as an OSC controller would
        time.sleep(0.75)
        shows = page.evaluate(f"""(() => {{ const row = updaters[{first!r}].rowEls[{pid!r}];
          return [row.querySelector('input[type=number]').value, fmt(STATE.instances.find(i => i.id === {first!r})
            .params.find(p => p.id === {pid!r}).value)]; }})()""")
    assert panels == 0, f"{panels} modulator panels built before any was opened"
    assert opened == {"panels": 1, "shown": True, "beforeRange": True}, opened
    assert shows[0] == shows[1], f"its row shows {shows[0]}, the host has {shows[1]}"


# The node graph on this patch (#635): the view's rect, every box's frame on screen and the scrollbars.
GRAPH = """(() => {
  const v = document.querySelector('#graph .graph-view'), r = v.getBoundingClientRect();
  const rect = e => { const q = e.getBoundingClientRect(); return [q.left, q.top, q.right, q.bottom]; };
  const bar = c => { const b = v.querySelector('.graph-scroll.' + c); return b.hidden ? null : rect(b.firstChild); };
  return {view: [r.left, r.top, r.right, r.bottom], boxes: [...v.querySelectorAll('.node .frame')].map(rect),
          h: bar('h'), v: bar('v'), zoom: +v.querySelector('svg > g').transform.baseVal[1].matrix.a};
})()"""


def inside(box, view, slack=1.0):
    return (box[0] >= view[0] - slack and box[1] >= view[1] - slack
            and box[2] <= view[2] + slack and box[3] <= view[3] + slack)


def settled_graph(page):
    time.sleep(0.3)                         # a frame or two: the wheel's zoom waits for one
    return page.evaluate(GRAPH)


@needs_browser
@on_windows
def test_every_box_of_a_big_patch_can_be_reached_in_the_node_graph(app):
    # #635: with this patch (about 6,700 × 3,800 graph units) Fit stopped at 1:4 and left the lower
    # boxes cut off, and nothing scrolled to them. Fit shows every box, and zoomed in, the
    # scrollbars reach every edge of the patch: dragged to an end, its last boxes are in view.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        page.evaluate("graphFit(); 1")
        fitted = settled_graph(page)
        view = fitted["view"]
        middle = ((view[0] + view[2]) / 2, (view[1] + view[3]) / 2)
        for _ in range(12):                 # zoomed in, about the middle
            page.wheel(*middle, -400)
            time.sleep(0.05)
        near = settled_graph(page)
        ends = {}
        for axis, far in (("v", (0, 1)), ("h", (1, 0))):
            for end in ("first", "last"):
                bar = settled_graph(page)[axis]
                assert bar, f"no {axis} scrollbar zoomed in at {near['zoom']:.2f}"
                at = ((bar[0] + bar[2]) / 2, (bar[1] + bar[3]) / 2)
                d = 4000 if end == "last" else -4000
                page.drag(at, (at[0] + d * far[0], at[1] + d * far[1]))
                ends[axis, end] = settled_graph(page)
    assert len(fitted["boxes"]) > 30, "the node graph shows this patch's boxes"
    out = [b for b in fitted["boxes"] if not inside(b, view)]
    assert not out, f"Fit left {len(out)} of {len(fitted['boxes'])} boxes out of view (zoom {fitted['zoom']:.3f})"
    assert fitted["h"] is None and fitted["v"] is None, "scrollbars with every box in view"
    assert near["zoom"] > 0.5 and sum(inside(b, view) for b in near["boxes"]) < len(near["boxes"])
    edges = {("v", "first"): lambda b: b[1], ("v", "last"): lambda b: -b[3],
             ("h", "first"): lambda b: b[0], ("h", "last"): lambda b: -b[2]}
    for (axis, end), got in ends.items():
        edge = min(got["boxes"], key=edges[axis, end])         # the patch's top, bottom, left or right box
        lo, hi = (edge[1], edge[3]) if axis == "v" else (edge[0], edge[2])
        span = (view[1], view[3]) if axis == "v" else (view[0], view[2])
        assert lo >= span[0] - 1 and hi <= span[1] + 1, f"the {axis} scrollbar's {end} end leaves {edge} out of {view}"


@needs_browser
@on_windows
def test_the_find_box_opens_the_group_a_box_is_in_selects_it_and_brings_it_into_view(app):
    # #670: the PTZ head of this patch sits inside the NDI PTZ Group, so it shows only once that Group
    # is opened; found by part of its name, picking it opens the Group, selects it and centres it.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        page.evaluate("graphOpen(null); 1")
        hits = page.evaluate("graphFound('ptz head').map(f => [f.id, f.group, f.group_name])")
        listed = page.evaluate("[...document.querySelectorAll('.graph-find-list li .label')].map(l => l.textContent)")
        page.evaluate("graphPickFound(0); 1")
        got = settled_graph(page)
        picked = page.evaluate("({opened: graphReport().opened, selected: graphSelected(),"
                               " list: !!document.querySelector('.graph-find-list'),"
                               " box: (b => b && [b.left, b.top, b.right, b.bottom])(document.querySelector("
                               "'#graph .node[data-id=\"ndi_ptz_head\"] .frame')?.getBoundingClientRect())})")
        # Edit > Find in node graph with the pane hidden: the pane is shown and its find box has the focus
        page.evaluate("api('/api/layout', {op: 'hide', pane: 'graph'})")
        hidden = page.evaluate("new Promise(r => { const t = Date.now(), f = () => $('parked').contains($('graph'))"
                               " || Date.now() - t > 5000 ? r($('parked').contains($('graph'))) : setTimeout(f, 100); f(); })")
        page.evaluate("graphFind()")
        focused = page.evaluate("document.activeElement.className")
    assert hits[0] == ["ndi_ptz_head", "ndi_ptz", "NDI PTZ"], hits
    assert listed[0] == "NDI PTZ head"
    assert picked["opened"] == "ndi_ptz" and picked["selected"] == ["ndi_ptz_head"], picked
    assert not picked["list"], "the matches close once one is picked"
    assert picked["box"] and inside(picked["box"], got["view"]), (picked["box"], got["view"])
    assert got["zoom"] >= 1 - 1e-6
    assert hidden, "the Node graph pane was hidden"
    assert focused == "graph-find", focused


def test_page_profile_help_runs():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "page_profile.py"), "--help"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "--patch" in p.stdout and "own_copy.ps1" in p.stdout


@needs_browser
@on_windows
def test_a_compositors_layers_and_a_bus_routers_buses_have_the_parameters_menu(app):
    """Right-click offers Show in Group controls there as on any row (2026-12-25: these two lists are
    built apart from the others, without it, so a layer's opacity and blend couldn't be added)."""
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(app.state()["instances"]))
        pin_all(page)
        for iid, rows, pids in (("side_a_blend", ".layers .param", ("opacity1", "mode1")), ("fx_loop_router", ".bus-row", ("program",))):
            reveal(page, iid)
            seen = page.evaluate(
                f"(() => {{ const out = []; for (const row of updaters[{iid!r}].box.querySelectorAll({rows!r})) {{"
                " row.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 50, clientY: 50}));"
                " out.push(document.body.innerText); } return out; })()")
            for pid in pids:
                assert any("Show in Group controls (" in t and f"/lumensynth/{iid}/{pid})" in t for t in seen), (iid, pid)


@needs_browser
@on_windows
def test_hiding_midi_learn_keeps_the_modulator_button_in_a_narrow_pane(app):
    # The LFO is played in a show; MIDI Learn is set-up. A pane under 420 px used to hide both.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        pin_all(page)
        got = page.evaluate("""(() => {
          const pane = $('instances'), out = {};
          showMidiLearn(false);
          for (const width of [380, 300, 700]) {
            pane.style.width = width + 'px';
            const row = [...pane.querySelectorAll('.param')].find(r => r.querySelector('button.mod') && r.offsetWidth);
            const mod = row.querySelector('button.mod').getBoundingClientRect(), box = row.getBoundingClientRect();
            const midi = [...row.querySelectorAll('.midi')].filter(m => m.offsetWidth).length;
            out[width] = {shown: mod.width > 0, inside: mod.left >= box.left && mod.right <= box.right + 1, midi};
          }
          pane.style.width = ''; showMidiLearn(true);
          return out;
        })()""")
    assert got == {w: {"shown": True, "inside": True, "midi": 0} for w in ("380", "300", "700")}, got
