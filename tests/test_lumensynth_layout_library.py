"""The layout editor's Library (scoobiekw/MagicLumenSynth#845; controller_page/builder.js): the controls
a page can have, browsed by where they sit in the patch, filtered by type, found by name and added,
on the Performance instrument in a browser."""
import json
import os
import sys
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from controller_browser import WAIT  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from test_lumensynth_layout_builder import BUILDER  # noqa: E402
from test_lumensynth_layout_builder import CODE  # noqa: E402
from test_lumensynth_layout_builder import ctx  # noqa: E402,F401
from test_lumensynth_layout_builder import placed  # noqa: E402
from test_lumensynth_layout_builder import running  # noqa: E402,F401
from test_lumensynth_layout_builder import served  # noqa: E402,F401

HUE = "/lumensynth/side_a_s1_color/hue_shift"
LISTED = "[...document.querySelectorAll('#elist .erow button:first-child')]"
PLACES = "[...document.querySelectorAll('#elist .eplace')]"
# every row, by going into every place in turn: its row, and that each place's count is what it then lists
WALK = """(() => { const rows = [], wrong = [], find = s => [...document.querySelectorAll(s)];
  const walk = () => { const keys = find('#elist .eplace').map(b => [b.dataset.key, +b.textContent.match(/\\((\\d+)\\)/)[1]]);
    const mine = find('#elist .erow button:first-child').map(b => ({...b.row, on: b.row.on ? b.row.on.length : 0, waits: null})); rows.push(...mine);
    let count = mine.filter(r => !r.whole).length;
    for (const [key, said] of keys) { find('#elist .eplace').find(b => b.dataset.key === key).click();
      const got = walk(); if (got !== said) wrong.push([key, said, got]); count += got;
      const up = find('#etrail button:not(#ewiden)'); up[up.length - 2].click(); }
    return count; };
  walk(); return {rows, wrong}; })()"""

TOAST = "document.getElementById('etoast').classList.contains('on')"
FADER_ID = f"{BUILDER}.items.find(i => i.w.kind === 'fader' && !i.tabs && !i.parent).id"
# the first {"do": ...} the page sends ends its socket: `%s` says how
DROPPED = """(() => { const send = WebSocket.prototype.send; window.drops = 0;
  WebSocket.prototype.send = function (text) { const me = this;
    if (window.drops || !text.includes('"do":')) return send.call(me, text);
    window.drops++; %s }; })()"""


@pytest.fixture
def page(served):  # noqa: F811
    """(host, builder, the page in a browser, editing with its Library open)."""
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1060, 600), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        b.evaluate("document.getElementById('eaddb').click()")
        yield host, builder, b


def go(b, key):
    b.evaluate(f"{PLACES}.find(e => e.dataset.key === {json.dumps(key)}).click()")


def find(b, text):
    b.evaluate(f"(() => {{ const f = document.getElementById('efind'); f.value = {json.dumps(text)}; f.dispatchEvent(new Event('input')); }})()")


def pick(b, type_):
    b.evaluate(f"document.querySelector('#etypes button[value=\"{type_}\"]').click()")


def trail(b):
    return b.evaluate("[...document.querySelectorAll('#etrail button:not(#ewiden)')].map(e => e.textContent)")


def texts(b, of=LISTED):
    return b.evaluate(f"{of}.map(e => e.textContent)")


def added(b, why):
    until_true(b, f"{BUILDER}.pending === 0 && ({BUILDER}.selected || '').startsWith('added/')", why=why)
    return b.evaluate(f"{BUILDER}.selected")


def undo(b, wid):
    b.evaluate("document.getElementById('eundo').click()")
    until_true(b, f"{BUILDER}.pending === 0 && !{BUILDER}.items.some(i => i.id === '{wid}')", why="Undo left it")


def drag_out(b, element, x=300, y=300):
    """Drag the button `element` to a point of the canvas."""
    start, end = b.evaluate(f"(() => {{ const r = {element}.getBoundingClientRect(), s = document.getElementById('eov').getBoundingClientRect();"
                            f" return [[r.left + 40, r.top + r.height / 2], [s.left + {x} * s.width / 1024, s.top + {y} * s.height / 768]]; }})()")
    b.drag(start, end, steps=6)


def offered(builder):
    """What Add… listed on the Perform page before the Library: each row's binding, or what it copies or adds whole."""
    has, fresh = builder.reading["offered"], builder.reading["fresh"]
    follows = layout_builder.follows(next(p for p in fresh["pages"] if p["id"] == "perform"), has)
    binds = [{"address": p["address"]} for m in has.modules for p in m["params"]] + [{"x": p["x"], "y": p["y"]} for p in has.pads]
    binds += [p["bind"] for g in follows for p in (*g["params"], *g["pads"])]
    return ({json.dumps(bind, sort_keys=True) for bind in binds}, {o["id"] for o in has.wholes},
            {w["id"]: w["why"] for p in layout_builder.palette(fresh) for w in p["widgets"]})


@in_a_browser
def test_the_library_offers_all_that_add_did_and_every_count_is_what_the_level_shows(page):
    _, builder, b = page
    binds, wholes, copies = offered(builder)
    walked = b.evaluate(WALK)
    assert walked["wrong"] == []
    assert {json.dumps(r["bind"], sort_keys=True) for r in walked["rows"] if "bind" in r} == binds
    assert {r["whole"] for r in walked["rows"] if "whole" in r} == wholes
    assert {r["from"] for r in walked["rows"] if "from" in r} == set(copies)
    refused = {r["from"]: r["why"] for r in walked["rows"] if r.get("why")}
    assert refused and refused == {i: why for i, why in copies.items() if why and not i.startswith("perform/")}
    every = len(walked["rows"])
    for type_ in ("fader", "button", "choice", "colour_pad", "xy"):     # held from level to level, every count still true
        pick(b, type_)
        walked = b.evaluate(WALK)
        assert walked["wrong"] == [] and 0 < len(walked["rows"]) < every
        assert not [r for r in walked["rows"] if r.get("whole")]
    pick(b, "")
    b.evaluate("document.getElementById('eunplaced').click()")
    assert b.evaluate(WALK)["wrong"] == []


@in_a_browser
def test_a_control_is_reached_by_group_then_module_and_the_trail_goes_back(page):
    _, _, b = page
    heads = b.evaluate("[...document.querySelectorAll('#elist p')].map(e => e.textContent)")
    assert heads == ["This page's tabs", "Groups", "Modules in no Group", "The show", "Not in the patch"]
    pick(b, "fader")
    go(b, "side_a")
    go(b, "side_a_s1_color")
    assert trail(b)[:2] == ["Patch", "Side A"] and len(trail(b)) == 3
    assert b.evaluate(f"{LISTED}.some(e => e.row.bind.address === '{HUE}')") and not b.evaluate(f"{LISTED}.some(e => e.row.type !== 'float')")
    b.evaluate("document.querySelectorAll('#etrail button')[1].click()")
    assert trail(b) == ["Patch", "Side A"]
    b.evaluate("document.querySelectorAll('#etrail button')[0].click()")
    assert trail(b) == ["Patch"] and b.evaluate("document.querySelector('#etypes button.on').value") == "fader"


@in_a_browser
def test_a_search_is_of_the_level_shown_or_of_the_whole_patch_and_says_where(page):
    _, _, b = page
    go(b, "side_a")
    find(b, "s1 hue")
    where = b.evaluate(f"{LISTED}.map(e => e.querySelector('small').textContent)")
    assert where and all(w.startswith("Side A › ") for w in where)
    b.evaluate("document.getElementById('ewiden').click()")
    where = b.evaluate(f"{LISTED}.map(e => e.querySelector('small').textContent)")
    assert any(w.startswith("Side B › ") for w in where) and trail(b) == ["Patch"]
    pick(b, "colour_pad")                                               # none of them is a colour
    assert texts(b) == []


@in_a_browser
def test_not_on_a_page_yet_lists_a_control_taken_off_its_page_with_the_type_and_the_search(page):
    host, builder, b = page
    fader = "[...%s].find(i => i.w.kind === 'fader' && !i.tabs && !i.parent)" % f"{BUILDER}.items"
    address, wid = b.evaluate(f"(() => {{ const i = {fader}; return [i.w.bind.address, i.id]; }})()")
    row = f"{LISTED}.find(e => e.row.bind && e.row.bind.address === {json.dumps(address)})"
    b.evaluate("document.getElementById('eunplaced').click()")
    find(b, address.split("/")[2])
    b.evaluate(f"{BUILDER}.select({json.dumps(wid)})")
    b.evaluate("document.getElementById('edelete').click()")
    until_true(b, f"{BUILDER}.pending === 0 && !!{row}", why="the control taken off is never listed")        # with the panel open
    pick(b, "button")
    assert not b.evaluate(f"!!{row}")
    pick(b, "fader")
    b.evaluate(f"{row}.click()")
    new = added(b, "the control never came back selected")
    assert placed(builder.reading["doc"], "perform")[new][0]["bind"] == {"address": address}
    until_true(b, f"!{row}", why="it is on the page, and still listed as on none")


@in_a_browser
def test_a_group_a_module_and_a_control_are_added_by_drag_and_by_tap_and_the_panel_stays(page):
    host, builder, b = page
    place = f"{PLACES}.find(e => e.dataset.key === '%s')"
    by_tap = f"{LISTED}.find(e => e.row.whole)"
    group = next(o["id"] for o in builder.reading["offered"].wholes if o["kind"] == "group")
    module = next(m["id"] for m in builder.reading["offered"].modules if (m["group"] or {}).get("id") == group
                  and any(p["type"] == "float" for p in m["params"]) and any(o["id"] == m["id"] for o in builder.reading["offered"].wholes))

    def one_step(act, kind, stays):
        act()
        new = added(b, f"the {kind} never came back selected")
        assert new.startswith(f"added/{kind}/") and trail(b) == stays
        assert b.evaluate("document.getElementById('eadd').classList.contains('open')")
        undo(b, new)
        assert controller_layout.FIELD not in host.patch()              # the one step it was
    one_step(lambda: drag_out(b, place % group), "container", ["Patch"])
    go(b, group)
    inside = trail(b)
    one_step(lambda: b.evaluate(f"{by_tap}.click()"), "container", inside)
    one_step(lambda: drag_out(b, place % module), "container", inside)
    go(b, module)
    inside = trail(b)
    one_step(lambda: b.evaluate(f"{by_tap}.click()"), "container", inside)
    fader = f"{LISTED}.find(e => e.row.type === 'float')"
    one_step(lambda: drag_out(b, fader), "fader", inside)
    one_step(lambda: b.evaluate(f"{fader}.click()"), "fader", inside)


@in_a_browser
def test_the_mark_of_a_control_on_a_page_shows_its_page_and_tab_and_selects_it(page):
    _, builder, b = page
    first, other = (t["id"] for t in builder.reading["doc"]["pages"][0]["tabs"][:2])
    assert b.evaluate(f"{BUILDER}.here.tab.id") == first
    mark = f"{LISTED}.find(e => e.row.bind && e.row.bind.address === %s).parentNode.querySelector('.emark')"
    go(b, "side_a")
    go(b, "side_a_s2_color")                                            # the second tab's: another tab of this page
    b.evaluate((mark % "'/lumensynth/side_a_s2_color/hue_shift'") + ".click()")
    until_true(b, f"{BUILDER}.here.tab?.id === '{other}' && {BUILDER}.items.some(i => i.id === {BUILDER}.selected)", why="its tab is never shown with it selected")
    assert b.evaluate(f"{BUILDER}.selected") == "perform/fader/side_a_s1_color/hue_shift"
    setup = next(p for p in builder.reading["doc"]["pages"] if p["menu"] == "setup")
    perform = {a for w, _ in placed(builder.reading["doc"], "perform").values() for a in controller_layout.addresses(w)}
    wid, address = next((w["id"], controller_layout.addresses(w)[0]) for w, _ in placed(builder.reading["doc"], setup["id"]).values()
                        if w["kind"] == "fader" and controller_layout.addresses(w)[0] not in perform)
    b.evaluate("document.querySelector('#etrail button').click()")
    find(b, address.split("/")[2])
    b.evaluate((mark % json.dumps(address)) + ".click()")               # another page's
    until_true(b, f"{BUILDER}.here.page?.id === {json.dumps(setup['id'])} && {BUILDER}.items.some(i => i.id === {BUILDER}.selected)",
               why="its page is never shown with it selected")
    assert b.evaluate(f"{BUILDER}.selected") == wid


@in_a_browser
def test_after_a_search_the_keys_are_the_pages_again_once_a_control_is_selected(page):
    _, _, b = page
    b.evaluate("document.getElementById('efind').focus()")
    find(b, "hue")
    x, y = b.evaluate(f"(() => {{ const i = {BUILDER}.items.find(i => i.w.kind === 'fader' && !i.tabs && !i.parent), [x, y, w, h] = {BUILDER}.frameOf(i),"
                      " s = document.getElementById('eov').getBoundingClientRect(); return [s.left + (x + w / 2) * s.width / 1024, s.top + (y + h / 2) * s.height / 768]; })()")
    b.drag([x, y], [x, y], steps=1)
    assert b.evaluate(f"!!{BUILDER}.selected && document.activeElement.id") != "efind"
    b.evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Delete', bubbles: true}))")
    until_true(b, f"({BUILDER}.state.undo || '').startsWith('Remove ')", why="Delete was still the search's")


@in_a_browser
def test_a_tap_is_not_lost_when_the_layout_changes_under_the_finger(page):
    _, _, b = page
    find(b, "s1 hue")
    row = f"{LISTED}[0]"
    x, y = b.evaluate(f"(() => {{ const r = {row}.getBoundingClientRect(); return [r.left + 60, r.top + r.height / 2]; }})()")
    b.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", buttons=1, clickCount=1)
    wid = b.evaluate(f"{BUILDER}.items.find(i => i.w.kind === 'fader' && !i.tabs && !i.parent).id")
    b.evaluate(f"{BUILDER}.ask({{do: 'remove', page: 'perform', id: {json.dumps(wid)}}})")
    until_true(b, f"{BUILDER}.pending === 0 && !!{BUILDER}.state.undo", why="the edit never came back")
    b.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", buttons=0, clickCount=1)
    added(b, "the tap added nothing")


@in_a_browser
def test_a_moment_with_no_page_known_doesnt_lose_the_place(page):
    _, _, b = page
    go(b, "follows")
    go(b, "follows 2")
    inside = trail(b)
    assert len(inside) == 3
    hide = "document.getElementById('stage').firstChild.style.display = '%s'; window.__lumen.builder.select(null)"
    b.evaluate(hide % "none")                                           # as while a layout is being put back
    assert b.evaluate(f"{BUILDER}.here.page") is None and trail(b) == ["Patch"]
    b.evaluate(hide % "")
    assert trail(b) == inside


@in_a_browser
def test_a_text_and_a_box_are_added_and_the_text_is_set_from_edit(page):
    _, builder, b = page
    go(b, "blank")
    b.evaluate(f"{LISTED}[1].click()")
    box = added(b, "the box never came back selected")
    assert box.startswith("added/container/") and builder.reading["nodes"][box]
    b.evaluate(f"{LISTED}[0].click()")
    until_true(b, f"({BUILDER}.selected || '').startsWith('added/label/')", why="the text never came back selected")
    b.evaluate("document.getElementById('eedit').click()")
    b.evaluate("(() => { const f = document.getElementById('ename'); f.value = 'Act two'; f.dispatchEvent(new Event('change')); })()")
    until_true(b, "[...document.querySelectorAll('.n')].some(e => e.textContent === 'Act two' && e.getClientRects().length)", why="the text isn't drawn")


@in_a_browser
def test_an_edit_whose_socket_goes_as_it_is_sent_is_made_on_the_next_one(page):
    host, _, b = page
    wid = b.evaluate(FADER_ID)
    b.evaluate(DROPPED % "me.close();")
    b.evaluate(f"{BUILDER}.select({json.dumps(wid)}); document.getElementById('edelete').click()")
    until_true(b, "window.drops === 1 && document.body.className === 'on' && "
               f"{BUILDER}.pending === 0", why="the edit was never answered")
    assert controller_layout.FIELD in host.patch(), "the edit was lost"
    assert not b.evaluate(f"{BUILDER}.items.some(i => i.id === {json.dumps(wid)})")
    b.evaluate("document.getElementById('eundo').click()")
    until_true(b, f"{BUILDER}.pending === 0 && {BUILDER}.items.some(i => i.id === {json.dumps(wid)})", why="Undo didn't bring it back")
    assert controller_layout.FIELD not in host.patch()                  # one step: it was made once


@in_a_browser
def test_an_edit_made_whose_answer_goes_with_its_socket_is_not_made_again(page, monkeypatch):
    host, builder, b = page
    edit, made = builder.edit, []

    def lost_the_first_time(who, op):
        state = edit(who, op)
        made.append(op["do"])
        if len(made) == 1:
            who.drop()
        return state
    monkeypatch.setattr(builder, "edit", lost_the_first_time)
    b.evaluate(f"{BUILDER}.select({FADER_ID}); document.getElementById('ecopy').click()")
    copy = added(b, "the copy never came back selected")
    b.evaluate("document.getElementById('eundo').click()")
    until_true(b, f"{BUILDER}.pending === 0 && !{BUILDER}.items.some(i => i.id === '{copy}')", why="Undo left it")
    assert made == ["copy", "undo"] and controller_layout.FIELD not in host.patch()
    assert not b.evaluate(TOAST)


@in_a_browser
def test_an_edit_that_cannot_be_asked_again_is_said_to_be_in_doubt(page, monkeypatch):
    host, builder, b = page
    end = builder.end

    def someone_else_has_it(who):               # another page takes the turn as this one's socket goes
        end(who)
        builder.editor = builder.editor or types.SimpleNamespace(closed=False, local=False)
    monkeypatch.setattr(builder, "end", someone_else_has_it)
    monkeypatch.setattr(builder, "begin", lambda who: builder._allowed(who))
    b.evaluate(DROPPED % "me.close();")
    b.evaluate(f"{BUILDER}.select({FADER_ID}); document.getElementById('edelete').click()")
    until_true(b, TOAST, why="the page never said anything")
    said = b.evaluate("document.getElementById('etoast').textContent")
    assert "Another controller is editing" in said and "may not have been made" in said
    assert not b.evaluate(f"{BUILDER}.on") and controller_layout.FIELD not in host.patch()


@in_a_browser
def test_an_edit_the_app_started_again_since_knows_nothing_of_is_in_doubt_and_editing_goes_on(page):
    host, builder, b = page
    b.evaluate(DROPPED % "me.close();")
    builder.layout.epoch = "the next run's"
    b.evaluate(f"{BUILDER}.select({FADER_ID}); document.getElementById('edelete').click()")
    until_true(b, TOAST, why="the page never said anything")
    assert "may not have been made" in b.evaluate("document.getElementById('etoast').textContent")
    until_true(b, f"{BUILDER}.on && {BUILDER}.pending === 0 && {BUILDER}.items.length > 20", why="it never edits again")
    assert controller_layout.FIELD not in host.patch()


@in_a_browser
def test_an_edit_not_sent_yet_is_not_answered_by_a_message_with_no_number(page, monkeypatch):
    host, builder, b = page
    begin = builder.begin

    def told_first(who):                        # its editing is over, before it is told it may
        who.tell(None, error="Video Out is on air")
        return begin(who)
    monkeypatch.setattr(builder, "begin", told_first)
    b.evaluate(f"{BUILDER}.select({FADER_ID})")
    b.evaluate("window.clicked = false; window.waiting = setInterval(() => { if (document.body.className !== 'off') return;"
               " clearInterval(window.waiting); document.getElementById('edelete').click(); window.clicked = true; }, 1); 0")
    builder.editor.drop()
    until_true(b, f"window.clicked && {TOAST}", why="the page never said anything")
    said = b.evaluate("document.getElementById('etoast').textContent")
    assert said == "Video Out is on air. Your last edit may not have been made" and controller_layout.FIELD not in host.patch()


BOXES = """(() => { const box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
    return {bar: box(document.getElementById('ebar')), library: box(document.getElementById('eadd')), window: [innerWidth, innerHeight],
            buttons: [...document.querySelectorAll('#ebar button')].filter(e => e.offsetWidth).map(e => [e.id, ...box(e)])}; })()"""


@in_a_browser
def test_in_a_narrow_window_every_button_of_the_bar_is_on_screen_and_clear_of_the_library(page):
    """The user, 2026-12-22: "up arrow to move edit bar draws half off screen on ipad"."""
    _, _, b = page
    for width, height in ((1024, 768), (820, 1180), (768, 1024)):
        b.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        until_true(b, f"innerWidth === {width}")
        for top in (False, True):
            if b.evaluate("document.getElementById('ebar').classList.contains('top')") != top:
                b.evaluate("document.getElementById('eflip').click()")
            until_true(b, "document.documentElement.style.getPropertyValue('--ebar') === document.getElementById('ebar').offsetHeight + 'px'",
                       why="the page never learnt the bar's height")
            seen = b.evaluate(BOXES)
            assert seen["window"] == [width, height] and len(seen["buttons"]) >= 14
            for name, left, over, right, under in seen["buttons"]:
                assert left >= 0 and over >= 0 and right <= width and under <= height, (name, width, top)
            bar, library = seen["bar"], seen["library"]
            assert library[1] >= bar[3] or library[3] <= bar[1], (width, top, bar, library)
            assert library[0] >= 0 and library[1] >= 0 and library[2] <= width and library[3] <= height


@in_a_browser
def test_a_tablet_only_plays_and_a_page_with_a_mouse_is_offered_the_editor(served):  # noqa: F811
    """The user, 2026-12-22: "let's remove editor control from iPad. The editor to be useful is a keyboard and mouse tool"."""
    _, builder, controller = served
    offered = "getComputedStyle(document.getElementById('ebtn')).display !== 'none'"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1060, 600), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, offered, why="a page with a mouse isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        b.call("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=2, mobile=True)
        b.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        until_true(b, "matchMedia('(pointer: coarse)').matches", why="the browser never passed for a tablet")
        until_true(b, f"!({offered}) && !{BUILDER}.on", why="a tablet is still offered the editor")
        end = time.monotonic() + WAIT
        while builder.editor is not None:                               # another page may edit now
            assert time.monotonic() < end, "the page kept the turn at editing"
            time.sleep(0.05)
        b.call("Page.reload")
        wait_for_the_layout(b)
        until_true(b, "document.body.className === 'on'")
        assert not b.evaluate(offered)
