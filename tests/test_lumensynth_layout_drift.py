"""An edited page of the controller layout when its patch changes (scoobiekw/MagicLumenSynth#839, ADR
0016): a widget whose module is gone stays, greyed and unbound, and binds again when it is back; what
the generator would have put on an edited page waits in the unplaced tray. By a patch made up here,
running with a Builder, and on the Performance instrument; skips without an OpenGL 3.3 context."""
import copy
import json
import os
import sys
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_controls  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_layout_builder import BUILDER  # noqa: E402
from test_lumensynth_layout_builder import running  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_builder import served  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_cards import MADE_UP  # noqa: E402
from test_lumensynth_layout_cards import ctx  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_controls import hears  # noqa: E402
from test_lumensynth_layout_controls import sends  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402

ME = object()


class Rig:
    """A running patch, its served layout and the page that edits it."""

    def __init__(self, host, builder):
        self.host, self.builder = host, builder
        builder.begin(ME)

    def edit(self, **op):
        return self.builder.edit(ME, op)

    def app(self, *edits):
        """An edit in the app: the served layout follows, and the builder's state after."""
        self.host.at_next_frame(lambda: self.host.apply_edits(list(edits)))
        self.builder.layout.refresh(force=True)     # the fixtures look for changes of the Layout document alone
        return self.builder.state()

    def nodes(self, wid):
        """The nodes both controllers are served for widget `wid`."""
        every, todo = {}, [self.builder.layout.root]
        while todo:
            n = todo.pop()
            assert n[0] not in every
            every[n[0]] = n
            todo.extend(n[5])
        return [every[i] for i in self.builder.state()["nodes"].get(wid, []) if i in every]


@pytest.fixture
def made_up(ctx, tmp_path):  # noqa: F811
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(MADE_UP))
        h.set_time(0.1)
        h.run_frame()
        builder = layout_builder.Builder(h)
        builder.layout = ServedLayout(lambda: touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances))[0],
                                      lambda: json.dumps(h.patch(), sort_keys=True), arrange=builder.arrange)
        builder.layout.refresh()
        yield Rig(h, builder)


def of(page, instance):
    """The widgets of `page` that play a parameter of `instance` alone."""
    return [w for w, _ in controller_layout.placed(page) if controller_layout.addresses(w)
            and all(a.split("/")[2] == instance for a in controller_layout.addresses(w))]


def page_with(state, instance):
    return next(p for p in state["doc"]["pages"] if of(p, instance))


def page_of(state, page):
    return next(p for p in state["doc"]["pages"] if p["id"] == page)


def grey(nodes):
    return layout_tree._TYPES[nodes[0][1]] == "BOX" and not any(sends(n) or hears(n) for n in nodes)


def moved(page, w):
    x, y, width, height = next(f for v, f in controller_layout.placed(page) if v["id"] == w["id"])
    return {"do": "move", "page": page["id"], "id": w["id"], "frame": [x + 8, y + 8, width, height]}


# --- unbound widgets

def test_a_module_removed_leaves_its_widgets_grey_where_they_stand_and_undo_binds_them_again(made_up):
    state = made_up.edit(do="new_page", menu="inputs")
    state = made_up.edit(do="add", page="own:1", whole="tint", at=[100, 100])
    state = made_up.edit(do="add", page="own:1", bind={"address": "/lumensynth/rings/spin"}, at=[700, 100])
    page = page_of(state, "own:1")
    theirs, kept = of(page, "tint"), of(page, "rings")
    before = {w["id"]: made_up.nodes(w["id"]) for w in theirs}
    stands = {w["id"]: frame for w, frame in controller_layout.placed(page)}
    assert theirs and state["unbound"] == {} and not any(map(grey, before.values()))
    state = made_up.app({"op": "remove_instance", "id": "tint"})
    assert page_of(state, "own:1")["widgets"] == page["widgets"] and state["notes"] == []
    assert state["unbound"] == {w["id"]: controller_layout.addresses(w)[0] for w in theirs}
    for w in theirs:
        nodes = made_up.nodes(w["id"])
        assert grey(nodes) and layout_tree._rect(nodes[0]) == stands[w["id"]], w["id"]
        assert "".join(layout_tree._label_text(n) for n in nodes[1:]) == controller_layout.addresses(w)[0].removeprefix("/lumensynth/")
    assert not grey(made_up.nodes(kept[0]["id"]))
    # and so has the file File > Export writes
    patch, instances = made_up.host.patch(), dict(made_up.host.graph.instances)
    xml, info = touchosc_export.xml_for_patch(patch, instances)
    data, info = layout_tree.exported(xml, info, patch[controller_layout.FIELD], None, layout_controls.Maker(patch, instances))
    text = zlib.decompress(data).decode()
    assert info["notes"] == [] and all(a.split("/")[-1].split("_")[-1] in text for a in state["unbound"].values())
    assert not any(f">{a}<" in text or f"[{a}" in text for a in state["unbound"].values())
    assert layout_builder.can(theirs[1], made_up.builder.reading["offered"])          # to rebind
    state = made_up.app({"op": "undo"})
    assert state["unbound"] == {} and page_of(state, "own:1")["widgets"] == page["widgets"]
    assert all([n[0] for n in made_up.nodes(wid)] == [n[0] for n in nodes] and not grey(made_up.nodes(wid)) for wid, nodes in before.items())


def test_a_generated_page_edited_keeps_the_widgets_of_a_module_removed_and_one_can_be_rebound_or_deleted(made_up):
    state = made_up.builder.state()
    page = page_with(state, "tint")
    w = next(v for v in of(page, "tint") if v["kind"] == "fader")
    page = page_of(made_up.edit(**moved(page, w)), page["id"])
    mine = [v["id"] for v in of(page, "tint")]
    state = made_up.app({"op": "remove_instance", "id": "tint"})
    assert [v["id"] for v in of(page_of(state, page["id"]), "tint")] == mine and set(state["unbound"]) == set(mine) and state["notes"] == []
    assert all(grey(made_up.nodes(wid)) for wid in mine)
    spin = "/lumensynth/rings/spin"
    state = made_up.edit(do="bind", page=page["id"], id=w["id"], bind={"address": spin})
    assert w["id"] not in state["unbound"] and any(a.startswith(spin) for a in sends(made_up.nodes(w["id"])[0]))
    gone = next(i for i in mine if i != w["id"])
    state = made_up.edit(do="remove", page=page["id"], id=gone)
    assert gone not in state["unbound"] and gone not in state["names"]


def test_the_address_on_an_unbound_box_is_broken_over_lines_where_it_is_too_long():
    for width, height, most in ((45, 190, 9), (300, 40, 11), (75, 44, 11), (152, 114, 11)):
        nodes = layout_controls.unbound("w", [10, 20, width, height], "k", "/lumensynth/uvc1_color/saturation")
        size, texts = layout_tree._prop(nodes[1], "textSize"), [layout_tree._label_text(n) for n in nodes[1:]]
        assert "".join(texts) == "uvc1_color/saturation" and 8 <= size <= most
        assert all(len(t) * touchosc_export.TEXT_PX[size] <= width for t in texts)
        tops = [layout_tree._rect(n) for n in nodes[1:]]
        assert all(20 <= y and y + h <= 20 + height for _, y, _, h in tops) and len({n[0] for n in nodes}) == len(nodes)
    narrow = [layout_tree._label_text(n) for n in layout_controls.unbound("w", [0, 0, 26, 168], "k", "/lumensynth/uvc1_color/saturation")[1:]]
    assert "".join(narrow) == "uvc1_color/saturation" and max(map(len, narrow)) * touchosc_export.TEXT_PX[7] <= 26
    assert len(layout_controls.unbound("w", [0, 0, 20, 10], "k", "/lumensynth/uvc1_color/saturation")) == 2     # no room for lines


# --- the unplaced tray

def test_a_parameter_the_patch_gains_waits_in_the_tray_of_an_edited_page_and_stands_on_a_generated_one(made_up):
    gains = {"op": "show_on_group", "param": ["tint", "saturation"]}
    address = "/lumensynth/tint/saturation"

    def pages_with(doc):
        return {p["id"] for p in doc["pages"] for w, _ in controller_layout.placed(p) if address in controller_layout.addresses(w)}
    assert pages_with(made_up.builder.state()["doc"]) == set()
    state = made_up.app(gains)                      # nothing edited: on the page
    would = pages_with(state["doc"])
    assert would and state["doc"]["unplaced"] == []
    state = made_up.app({"op": "undo"})
    page = page_of(state, sorted(would)[0])
    state = made_up.edit(**moved(page, of(page, "rings")[0]))
    assert state["doc"]["unplaced"] == []
    before = page_of(state, page["id"])["widgets"]
    state = made_up.app(gains)
    assert pages_with(state["doc"]) == would - {page["id"]} and page_of(state, page["id"])["widgets"] == before
    entry, = state["doc"]["unplaced"]
    assert entry == {"address": address, "page": page["id"], "bind": {"address": address}}
    # one put on the page leaves the tray, comes back with Undo, and goes with its module
    state = made_up.edit(do="add", page=page["id"], bind=entry["bind"], centre=[500, 400])
    assert state["doc"]["unplaced"] == [] and page["id"] in pages_with(state["doc"])
    assert made_up.edit(do="undo")["doc"]["unplaced"] == [entry]
    assert made_up.app({"op": "remove_instance", "id": "tint"})["doc"]["unplaced"] == []
    assert made_up.host.patch()[controller_layout.FIELD]["unplaced"] == []            # told as it is drawn, not stored


def tabbed(**fields):
    def fader(name, **more):
        return {"id": f"perform/fader/{name}", "kind": "fader", "frame": [10, 100, 48, 200], **more}
    page = {"id": "perform", "source": "perform", "title": "Perform", "menu": "perform", "ownership": "generated",
            "tabs": [{"id": i, "label": i.upper()} for i in "abc"],
            "widgets": [fader("own", bind={"address": "/lumensynth/x/own"}, tabs=["a"]),
                        fader("each", bind={"address": {"a": "/lumensynth/x/one", "b": "/lumensynth/y/one"}}),
                        fader("strip", bind={"address": "/lumensynth/x/strip"})], **fields}
    return {"version": 1, "canvas": [1024, 768], "grid": 8, "pages": [page], "unplaced": []}


def test_the_tray_holds_what_an_edited_tab_alone_lacks():
    fresh = tabbed()
    doc = copy.deepcopy(fresh)
    page = doc["pages"][0]
    section, _ = layout_builder.edit(None, fresh, {"do": "remove", "page": "perform", "id": "perform/fader/each", "only": "b"})
    now = controller_layout.drawn(section, fresh)
    assert now["unplaced"] == [{"address": "/lumensynth/y/one", "page": "perform", "tab": "b", "bind": {"address": "/lumensynth/y/one"}}]
    controller_layout.mark_edited(page, [None, "a", "b", "c"])
    page["widgets"] = []
    now = controller_layout.drawn(controller_layout.stored(doc), fresh)
    assert [(u["address"], u.get("tab"), u["bind"]) for u in now["unplaced"]] == [
        ("/lumensynth/x/own", "a", {"address": "/lumensynth/x/own"}),
        ("/lumensynth/x/one", "a", {"address": "/lumensynth/x/one"}),
        ("/lumensynth/y/one", "b", {"address": "/lumensynth/y/one"}),
        ("/lumensynth/x/strip", None, {"address": "/lumensynth/x/strip"})]
    # one the user has on a page of their own is placed
    doc["pages"].append({"id": "own:1", "title": "Mine", "menu": "inputs", "ownership": "edited", "widgets": [
        {"id": "w", "kind": "fader", "frame": [0, 100, 48, 200], "bind": {"address": "/lumensynth/x/strip"}}]})
    now = controller_layout.drawn(controller_layout.stored(doc), fresh)
    assert "/lumensynth/x/strip" not in [u["address"] for u in now["unplaced"]]
    assert controller_layout.check(now) == now


# --- the Performance instrument

def test_a_side_that_loses_a_module_shows_it_unbound_on_its_tab_and_the_others_play_on(as_buttons, running):  # noqa: F811
    rig = Rig(*running)
    state = rig.builder.state()
    perform = page_of(state, "perform")
    w = next(v for v, _ in controller_layout.placed(perform) if v["kind"] == "fader" and len(v["bind"].get("address", ())) == 4
             and isinstance(v["bind"]["address"], dict) and "_color/" in str(v["bind"]))
    state = rig.edit(**moved(perform, w))
    tab, address = list(w["bind"]["address"].items())[1]
    state = rig.app({"op": "remove_instance", "id": address.split("/")[2]})
    assert state["notes"] == [] and w["id"] in state["names"] and address in state["unbound"].values()
    now = page_of(state, "perform")                 # every widget of the tabs edited is drawn, whatever tabs the generator makes now
    edited = {t["id"] for t in now["tabs"] if t.get("ownership") == "edited"}
    shown = controller_layout.showing(now)
    assert set(w["bind"]["address"]) == edited
    for v, _ in controller_layout.placed(now):
        assert rig.nodes(v["id"]) or v["kind"] == "container" or not edited & set(shown[v["id"]]), v["id"]
    nodes = rig.nodes(w["id"])
    boxes = [n for n in nodes if layout_tree._TYPES[n[1]] == "BOX" and not sends(n) and not hears(n)]
    played = {a.removesuffix("/norm") for n in nodes for a in sends(n)}
    assert boxes and address not in played and played >= set(w["bind"]["address"].values()) - {address}
    for v, (x, y, width, height) in controller_layout.placed(now):       # a grid's lines fill its frame, and no more
        lines = [n for n in rig.nodes(v["id"]) if (layout_tree._prop(n, "tag") or "").startswith("grid ")]
        for k in range(0, len(lines), 3) if len(lines) % 3 == 0 and (v.get("settings") or {}).get("columns") == 2 else ():
            _, _, w1, h1 = layout_tree._union([layout_tree._rect(n) for n in lines[k:k + 3]])
            assert abs(w1 - width) <= 2 and abs(h1 - height) <= 2, v["id"]
    # each Mirror grid's Off, a copy or made, finds the grid beside it and that finds it (OFF_SCRIPT, CHOICE_SCRIPT)
    offs, cards, todo = [], [], [rig.builder.layout.root]
    while todo:
        group = todo.pop()
        todo.extend(group[5])
        kids = {layout_tree._name(n): n for n in group[5]}
        for n in group[5]:
            tag, name = (layout_tree._prop(n, "tag") or "").split(), layout_tree._name(n)
            if name.endswith("_card_hatch"):        # inside its card, whatever that was scaled to
                _, _, width, height = layout_tree._rect(n)
                assert all(x >= 0 and y >= 0 and x + w1 <= width + 1 and y + h1 <= height + 1 for x, y, w1, h1 in map(layout_tree._rect, n[5])), name
            if name.endswith("_card") and layout_tree._name(group).startswith("perform_side_"):
                cards.append(name.removesuffix("_card") in kids)            # its Bypass dims it
            if tag[:1] == ["off"]:
                lines = [layout_tree._prop(kids[k], "tag").split() for k in (tag[2], tag[2] + "_line2", tag[2] + "_line3")]
                assert layout_tree._name(n) == tag[2] + "_bypass" and tag[2] + "_bypass_label" in kids
                assert all(line[:2] == ["grid", tag[1]] and len(line) == 4 and "off" not in line for line in lines)
                offs.append(tag[1])
    assert len(cards) == 12 and cards.count(False) == 1        # four tabs' Colour, Luma key and Geometry; one's Colour is gone
    assert len(offs) > 4 and set(offs) == {f"/lumensynth/side_{side}_s{n}_geo/mirror" for side in "ab" for n in (1, 2)}


def test_an_edited_page_whose_module_is_gone_is_still_in_its_menu_all_of_it_unbound(running):  # noqa: F811
    rig = Rig(*running)
    state = rig.builder.state()
    page = page_of(state, "setup:uvc1_color")
    names = {a.split("/")[2] for w, _ in controller_layout.placed(page) for a in controller_layout.addresses(w)}
    w = next(v for v, _ in controller_layout.placed(page) if v["kind"] == "fader")
    rig.edit(**moved(page, w))
    state = rig.app(*({"op": "remove_instance", "id": name} for name in sorted(names)))
    now = page_of(state, page["id"])
    assert page["source"] not in [p["source"] for p in rig.builder.reading["fresh"]["pages"]]
    assert now["title"] == page["title"] and state["pages"][page["id"]]["goes"] and grey(rig.nodes(w["id"]))
    state = rig.app({"op": "undo"})
    assert state["unbound"] == {} and not grey(rig.nodes(w["id"]))


def test_a_nest_page_whose_matrix_is_gone_is_all_unbound_and_comes_back_with_it(running):  # noqa: F811
    rig = Rig(*running)
    page = page_of(rig.builder.state(), "nest:sources")
    rig.edit(**moved(page, next(w for w, _ in controller_layout.placed(page) if w["kind"] == "crosspoint")))
    state = rig.app({"op": "remove_instance", "id": page["tabs"][0]["matrix"]})
    follow = [w["id"] for w, _ in controller_layout.placed(page) if w["kind"] in ("crosspoint", "mark_fader", "mark_xy", "preset")]
    assert follow and state["notes"] == [] and set(follow) <= set(state["unbound"])
    assert all(grey(rig.nodes(wid)) for wid in follow)
    state = rig.app({"op": "undo"})
    assert state["unbound"] == {} and state["notes"] == []


def test_everything_in_the_tray_can_be_added(running):  # noqa: F811
    rig = Rig(*running)
    fresh, offered = rig.builder.reading["fresh"], rig.builder.reading["offered"]
    doc = copy.deepcopy(fresh)
    for page in doc["pages"]:
        controller_layout.mark_edited(page, [None] + [t["id"] for t in page.get("tabs", [])])
        page["widgets"] = [w for w in page["widgets"] if w["kind"] == "tab_row"]
    section = controller_layout.stored(doc)
    tray = controller_layout.drawn(section, fresh)["unplaced"]
    assert "/lumensynth/tap" in [u["address"] for u in tray]
    for u in tray:
        how = {"from": u["from"]} if "from" in u else {"bind": u["bind"]}
        now, _ = layout_builder.edit(section, fresh, {"do": "add", "page": u["page"], "centre": [500, 400], **how, **({"only": u["tab"]} if "tab" in u else {})}, offered)
        assert not [v for v in controller_layout.drawn(now, fresh)["unplaced"] if (v["address"], v["page"]) == (u["address"], u["page"])], u


@in_a_browser
def test_the_page_says_what_an_unbound_widget_played_and_lists_the_tray_to_add_from(served):  # noqa: F811
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        # a strip fader taken away is in the tray, and comes back from there
        address, wid = b.evaluate(f"(() => {{ const i = {BUILDER}.items.find(i => i.w.kind === 'fader' && !i.tabs && !i.parent);"
                                  " return [i.w.bind.address, i.id]; })()")
        b.evaluate(f"{BUILDER}.select({json.dumps(wid)}); document.getElementById('edelete').click()")
        until_true(b, "document.getElementById('eaddb').textContent.startsWith('Library (')", why="the tray is never counted")
        b.evaluate("document.getElementById('eaddb').click(); document.getElementById('eunplaced').click()")
        b.evaluate(f"(() => {{ const f = document.getElementById('efind'); f.value = {json.dumps(address.split('/')[2])}; f.dispatchEvent(new Event('input')); }})()")
        rows = b.evaluate("[...document.querySelectorAll('#elist button')].filter(e => e.row).map(e => JSON.stringify(e.row.bind))")
        assert json.dumps({"address": address}, separators=(",", ":")) in rows
        b.evaluate(f"[...document.querySelectorAll('#elist button')].find(e => e.row && e.row.bind.address === {json.dumps(address)}).click()")
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/')", why="the control never came back selected")
        added = b.evaluate(f"{BUILDER}.selected")
        until_true(b, f"{BUILDER}.items.some(i => i.id === '{added}')", why="it is not shown")
        host.at_next_frame(lambda: host.apply_edits([{"op": "remove_instance", "id": address.split("/")[2]}]))
        builder.layout.refresh(force=True)
        until_true(b, f"!!{BUILDER}.state.unbound['{added}']", why="the page is never told it is unbound")
        b.evaluate(f"{BUILDER}.select('{added}')")
        assert f"unbound, was {address}" in b.evaluate("document.getElementById('ewhat').textContent")


ROW = {"format": 3, "instances": [
    *({"id": f"src{n}", "module": "geometry" if n == 2 else "pattern"} for n in (1, 2, 3)), {"id": "rings2", "module": "pattern"},
    {"id": "matrix1", "module": "matrix"}, {"id": "out", "module": "spout_out"}],
    "wires": [*({"from": [f"src{n}", "picture"], "to": ["matrix1", f"input{n}"]} for n in (1, 2, 3)),
              {"from": ["matrix1", "output1"], "to": ["out", "picture"]}],
    "groups": [{"id": "g", "name": "Sends", "members": ["matrix1", "rings2"], "ports": [], "controls": [
        {"id": "deck", "name": "Deck", "param": ["matrix1", "output1"]}, {"id": "spin", "name": "Spin", "param": ["rings2", "spin"]}]}]}


@pytest.fixture
def sends_row(ctx, tmp_path):  # noqa: F811
    """A Group's tab with a Matrix output's row on it, and its page."""
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(ROW))
        h.set_time(0.1)
        h.run_frame()
        builder = layout_builder.Builder(h)
        builder.layout = ServedLayout(lambda: touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances))[0],
                                      lambda: json.dumps(h.patch(), sort_keys=True), arrange=builder.arrange)
        builder.layout.refresh()
        yield Rig(h, builder)


def filtered(rig, *out):
    """Leave inputs `out` out of output 1, and only those; the builder's state after."""
    rig.host.apply_control_message("/lumensynth/matrix1/filter/clear", [])
    for n in out:
        assert rig.host.apply_control_message("/lumensynth/matrix1/filter/output1", [n, 0])
    rig.builder.layout.refresh(force=True)
    return rig.builder.state()


def row_of(state):
    """The one widget that plays the Matrix's output, on the page it shares with rings2."""
    page = next(p for p in state["doc"]["pages"] if of(p, "rings2"))
    mine = [w for w, _ in controller_layout.placed(page) if w["kind"] != "tab_row" and "matrix1" in json.dumps(w)]
    assert len(mine) == 1, [w["id"] for w in mine]
    return page, mine[0]


def offers(rig, wid):
    """{the input each button of the row `wid` sends: its frame}."""
    return {int(layout_tree._prop(n, "tag").split()[1]): layout_tree._rect(n) for n in rig.nodes(wid) if layout_tree._TYPES[n[1]] == "BUTTON"}


def test_a_page_edited_while_a_filter_is_on_follows_the_filter_after(sends_row):
    """A Matrix output's row is one control, however it is drawn (a button for each Source its Filter
    offers): a page edited while a Filter is on isn't left with the Sources it offered then (#941)."""
    rig = sends_row
    page, plain = row_of(rig.builder.state())
    page, row = row_of(filtered(rig, 2))
    assert (row["id"], row["kind"], row["bind"]) == (plain["id"], "choice", plain["bind"])
    assert all(abs(a - b) <= 1 for a, b in zip(row["frame"], plain["frame"]))
    x, y, w, h = row["frame"]
    rig.edit(do="move", page=page["id"], id=row["id"], frame=[x + 8, y + 8, w // 2, h])
    for out in ((2,), (3,), (1, 3), (), (1, 2, 3), (2,)):
        state = filtered(rig, *out)
        page, row = row_of(state)
        assert page["ownership"] == controller_layout.EDITED and row["frame"] == [x + 8, y + 8, w // 2, h]
        assert not state["unbound"] and not state["doc"]["unplaced"] and not state["notes"], out
        if not out:                                 # no Filter: a row of every Source again
            assert [layout_tree._TYPES[n[1]] for n in rig.nodes(row["id"])][0] == "RADIO"
            continue
        shown = offers(rig, row["id"])
        assert sorted(shown) == [n for n in (1, 2, 3) if n not in out]
        assert all(b[0] >= 0 and b[2] > 0 and b[2] <= w // 2 for b in shown.values())


def test_a_filtered_row_turned_by_the_user_stays_so(sends_row):
    rig = sends_row
    page, row = row_of(filtered(rig, 2))
    state = rig.edit(do="turn", page=page["id"], id=row["id"])
    assert not state.get("error"), state.get("error")
    for out in ((2,), (1,)):
        page, row = row_of(filtered(rig, *out))
        shown = [offers(rig, row["id"])[n] for n in (1, 2, 3) if n not in out]
        assert shown[0][0] == shown[1][0] and shown[0][1] + shown[0][3] <= shown[1][1]       # one under the other


def test_a_row_that_may_feed_back_is_one_control_too_and_stays_held(sends_row):
    """The buttons of the inputs that would feed back are held (#631), on an edited page as on a
    generated one, and the row is of every input again once nothing loops."""
    rig = sends_row
    page, plain = row_of(rig.builder.state())
    rig.edit(**moved(page, plain))
    loop = {"from": ["matrix1", "output1"], "to": ["src2", "picture"]}
    rig.app({"op": "add_wire", **loop})
    page, row = row_of(rig.builder.state())
    held = {int(layout_tree._prop(n, "tag").split()[1]): float(layout_tree._prop(n, "tag").split()[2])
            for n in rig.nodes(row["id"]) if layout_tree._TYPES[n[1]] == "BUTTON"}
    assert row["id"] == plain["id"] and sorted(held) == [1, 2, 3] and held[2] > 0 == held[1] == held[3]
    state = rig.app({"op": "remove_wire", **loop})
    page, row = row_of(state)
    assert layout_tree._TYPES[rig.nodes(row["id"])[0][1]] == "RADIO" and not state["doc"]["unplaced"]
