"""The In box of an opened Group: one point per source wired in from outside, named after it, from
which any number of wires can be dragged (adding another effect chain to a send, say). Before, it had
a point per wire, named after the member's port ("picture 2"), and none could be dragged, so another
chain needed a Router inside the Group. And a source dropped on a closed Group's box, to be patched
inside (the Group's inputs, groups.py). The real page, in a headless Edge or Chrome, with real mouse
events. Skips without one."""
import json
import os
import socket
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

pytestmark = [
    pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless"),
    pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't "
                                                       "reliably reach the page in time")]

# in the Group: two members fed by one source, one by a Matrix's named output, one by nothing yet,
# and a Delay, whose delay is a field input. Outside, "dots" feeds nothing
MEMBERS = ["first", "second", "third", "fourth"]
PATCH = {"format": 3, "instances": [
    {"id": "source", "name": "Rings", "module": "pattern", "position": [0, 0]},
    {"id": "sends", "name": "Sends", "module": "matrix", "position": [0, 300], "labels": {"output2": "FX send"}},
    *({"id": m, "module": "color", "position": [300, 150 * k]} for k, m in enumerate(MEMBERS)),
    {"id": "echo", "module": "delay", "position": [300, 600]},
    {"id": "dots", "name": "Dots", "module": "pattern", "position": [0, 520]},
    {"id": "out", "module": "video_out", "position": [600, 0]}],
    "wires": [{"from": ["source", "picture"], "to": ["sends", "input1"]}, {"from": ["source", "picture"], "to": ["first", "picture"]},
              {"from": ["source", "picture"], "to": ["second", "picture"]}, {"from": ["sends", "output2"], "to": ["third", "picture"]},
              {"from": ["first", "picture"], "to": ["out", "picture"]}],
    "groups": [{"id": "fx", "name": "FX", "members": [*MEMBERS, "echo"], "ports": [], "controls": [], "position": [300, 0]}]}

MIDDLE = "(e => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })"
NAMES = "[...document.querySelectorAll('#graph .node.group-edge')][0]?.querySelectorAll('.port-name') || []"
IN_PORTS = "[...document.querySelectorAll('#graph .node.group-edge .port-hit')].filter(h => h.dataset.dir === 'out')"


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    a = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=10, advertise=False)
    a.start()
    try:
        (tmp_path / "group.json").write_text(json.dumps(PATCH), encoding="utf-8")
        opened = a.open_patch_file(str(tmp_path / "group.json"))
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()


def wires(app):
    return sorted((*w["from"], *w["to"]) for w in app.state()["graph"]["wires"])


def until(check, seconds=8):
    end = time.monotonic() + seconds
    while not (got := check()) and time.monotonic() < end:
        time.sleep(0.1)
    return got


def test_in_has_a_named_point_per_source_and_any_number_of_wires_leave_it(app):
    before = wires(app)
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(PATCH["instances"]))
        page.evaluate("graphOpen('fx'); 1")
        named = f"[...({NAMES})].map(t => t.textContent)"
        assert until(lambda: page.evaluate(named) == ["Rings", "FX send"]), page.evaluate(named)
        time.sleep(0.5)                                     # the view has fitted the opened Group
        page.evaluate("document.querySelector('#graph svg').classList.add('far'); 1")       # zoomed out: still read
        assert page.evaluate(f"[...({NAMES})].every(t => getComputedStyle(t).display !== 'none')")
        end = page.evaluate(f"{MIDDLE}(document.querySelector('#graph .port-hit[data-key=\"fourth/picture/in\"]'))")
        for point, source in ((0, ("source", "picture")), (1, ("sends", "output2"))):       # the second takes the input over
            page.drag(page.evaluate(f"{MIDDLE}({IN_PORTS}[{point}])"), end)
            wanted = sorted([*before, (*source, "fourth", "picture")])
            assert until(lambda: wires(app) == wanted), wires(app)          # and every other chain keeps its own
        assert page.evaluate(named) == ["Rings", "FX send"]     # still a point a source
        # a Matrix output renamed: In follows
        assert app.edit([{"op": "label", "id": "sends", "port": "output2", "label": "Wet"}])["ok"]
        assert until(lambda: page.evaluate(named) == ["Rings", "Wet"]), page.evaluate(named)


def right_click(page, at):
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="right", clickCount=1)


MENU = "[...document.querySelectorAll('.menu > li')].map(li => li.textContent.trim()).filter(Boolean)"


def test_a_right_click_anywhere_inside_a_group_offers_the_way_back_to_the_patch(app):
    # the breadcrumb is at the top of the pane, and Esc isn't to be seen; TouchOSC's editor has it here
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(PATCH["instances"]))
        time.sleep(0.5)
        corner = "(r => [r.right - 12, r.bottom - 12])(document.querySelector('#graph svg').getBoundingClientRect())"
        boxes = lambda: page.evaluate("[...document.querySelectorAll('#graph .node')].map(n => n.dataset.id)")  # noqa: E731
        right_click(page, page.evaluate(corner))
        assert until(lambda: page.evaluate(MENU)) and "Back to the patch" not in page.evaluate(MENU)     # nowhere to go back to
        for kind in ("keyDown", "keyUp"):                   # close that menu: it stands where the next click goes
            page.call("Input.dispatchKeyEvent", type=kind, key="Escape", code="Escape", windowsVirtualKeyCode=27)
        assert until(lambda: not page.evaluate(MENU))
        for place in (corner, f"{MIDDLE}(document.querySelector('#graph .node[data-id=second]'))",
                      f"{MIDDLE}(document.querySelector('#graph .node.group-edge .head, #graph .node.group-edge'))"):
            page.evaluate("graphOpen('fx'); 1")
            assert until(lambda: "second" in boxes())
            time.sleep(0.5)                                 # the view has fitted the opened Group
            right_click(page, page.evaluate(place))
            assert until(lambda: page.evaluate(MENU)[:1] == ["Back to the patch"]), (place, page.evaluate(MENU))
            at = page.evaluate(f"{MIDDLE}(document.querySelector('.menu > li'))")
            page.drag(at, at, steps=1)
            assert until(lambda: "source" in boxes() and "second" not in boxes()), (place, boxes())


def port(page, key):
    """Where the port `key` ("box/port/in") is on the screen."""
    return page.evaluate(f"{MIDDLE}(document.querySelector('#graph .port-hit[data-key=\\\"{key}\\\"]'))")


def shift_drag(page, start, end):
    mouse = lambda kind, at, **kw: page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], modifiers=8, **kw)  # noqa: E731
    mouse("mouseMoved", start)
    mouse("mousePressed", start, button="left", clickCount=1)
    mouse("mouseMoved", end, button="left", buttons=1)
    mouse("mouseReleased", end, button="left", clickCount=1)


def press_delete(page, to):
    """Click the wire into `to` and press Delete."""
    at = page.evaluate(f"""(p => {{ const m = p.getScreenCTM(), q = p.getPointAtLength(p.getTotalLength() / 2)
        .matrixTransform(m); return [q.x, q.y]; }})(document.querySelector('#graph path.hit[data-to="{to}"]'))""")
    page.drag(at, at)
    assert page.evaluate("!!document.querySelector('#graph path.wire.selected')")
    page.evaluate("graphRemoveSelected(); 1")


def held(app):
    return [tuple(h["from"]) for h in app.state()["graph"]["groups"][0]["held"]]


def caught_up(page, app):
    """Wait until the page draws the wires and held sources the app has: a box's ports move as its rows come
    and go, so a port looked for sooner can be elsewhere by the time the mouse lets go."""
    shown = lambda: page.evaluate("[STATE.graph.wires.map(w => [...w.from, ...w.to]), STATE.graph.groups[0].held.map(h => h.from)]")  # noqa: E731
    now = lambda: [[list(w) for w in wires(app)], [list(h) for h in held(app)]]  # noqa: E731
    assert until(lambda: [sorted((got := shown())[0]), got[1]] == now()), (shown(), now())
    time.sleep(0.2)                                         # drawn, and the view fitted


def point_named(page, name):
    """Where the In box's point called `name` is."""
    names = page.evaluate(f"[...({NAMES})].map(t => t.textContent)")
    return page.evaluate(f"{MIDDLE}({IN_PORTS}[{names.index(name)}])")


def test_a_source_dropped_on_a_closed_group_waits_on_its_in_box_to_be_patched(app):
    before = wires(app)
    dots = ("dots", "picture")
    drawn = "!!document.querySelector('#graph .port-hit[data-key=\\\"fx/dots.picture/in\\\"]')"
    names = f"[...({NAMES})].map(t => t.textContent)"
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(PATCH["instances"]))
        time.sleep(0.5)                                     # the view has fitted
        box = f"{MIDDLE}(document.querySelector('#graph .node.group-box image'))"
        page.drag(port(page, "dots/picture/out"), page.evaluate(box))        # onto the box's body
        assert until(lambda: held(app) == [dots]), held(app)
        assert wires(app) == before                          # no wire yet
        assert until(lambda: page.evaluate(drawn))           # a row of its own on the box, with a wire
        assert page.evaluate("!!document.querySelector('#graph path.wire[data-to=\\\"fx/dots.picture\\\"]')")

        page.evaluate("graphOpen('fx'); 1")
        assert until(lambda: page.evaluate(names) == ["Rings", "FX send", "Dots"]), page.evaluate(names)
        caught_up(page, app)
        page.drag(point_named(page, "Dots"), port(page, "fourth/picture/in"))
        picture = sorted([*before, (*dots, "fourth", "picture")])
        assert until(lambda: wires(app) == picture), wires(app)
        caught_up(page, app)
        page.drag(point_named(page, "Dots"), port(page, "echo/delay/in"))        # a field input
        both = sorted([*picture, (*dots, "echo", "delay")])
        assert until(lambda: wires(app) == both), wires(app)
        for wanted in (picture, before):
            assert app.edit([{"op": "undo"}])["ok"]
            assert until(lambda: wires(app) == wanted), wires(app)
        assert held(app) == [dots]
        # unwiring a point's last wire keeps the point
        caught_up(page, app)
        x, y = port(page, "third/picture/in")
        page.drag([x, y], [x - 60, y + 90])
        assert until(lambda: held(app) == [dots, ("sends", "output2")]), held(app)
        assert ("sends", "output2", "third", "picture") not in wires(app)
        # beside the Group port the wire had, which stays, as a port does: "picture 3"
        assert until(lambda: page.evaluate(names) == ["Rings", "picture 3", "Dots", "FX send"]), page.evaluate(names)
        # and so does Delete
        caught_up(page, app)
        page.drag(point_named(page, "FX send"), port(page, "third/picture/in"))
        assert until(lambda: wires(app) == before), wires(app)
        assert app.edit([{"op": "remove_group_input", "id": "fx", "from": ["sends", "output2"]}])["ok"]
        caught_up(page, app)
        press_delete(page, "third/picture")
        assert until(lambda: ("sends", "output2") in held(app)), held(app)
        assert until(lambda: "FX send" in page.evaluate(names))

        # at the top level: a waiting row's wire dragged off lets the source go
        page.evaluate("graphOpen(null); 1")
        assert until(lambda: page.evaluate(drawn))
        caught_up(page, app)
        x, y = port(page, "fx/dots.picture/in")
        page.drag([x, y], [x - 40, y + 120])
        assert until(lambda: held(app) == [("sends", "output2")]), held(app)
        # and Delete does too
        caught_up(page, app)
        press_delete(page, "fx/sends.output2")
        assert until(lambda: held(app) == []), held(app)

        # onto a wired Group port: held, the wire left alone; with Shift: replaced, as on a Router
        caught_up(page, app)
        wired = "fx/picture/in"
        left = wires(app)
        page.drag(port(page, "dots/picture/out"), port(page, wired))
        assert until(lambda: held(app) == [dots]), held(app)
        assert wires(app) == left
        caught_up(page, app)
        shift_drag(page, port(page, "dots/picture/out"), port(page, wired))
        replaced = sorted([*(w for w in left if w != ("source", "picture", "first", "picture")), (*dots, "first", "picture")])
        assert until(lambda: wires(app) == replaced), wires(app)
