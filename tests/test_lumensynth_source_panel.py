"""The Source panel made of Blocks (lumensynth/source_panel.py, #936), switched on here alone, beside today's: what a
performer has on it, on the Performance instrument and on patches made up to be harder on it than any bundled one."""
import copy
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import source_panel  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from test_lumensynth_performance_instrument import ctx  # noqa: E402, F401
from test_lumensynth_performance_instrument import host  # noqa: E402

NAME = "Performance instrument: two sides, a crossfader and mirrors"
MATRIX = "sources"
TOUCHED = ("FADER", "XY", "RADIO", "BUTTON")
BEHIND = re.compile(r"_shield$")                            # what keeps touches from the controls under a popout


def everything_marked(patch):
    """Each source that is a module of its own with every parameter it has marked for performance."""
    grouped = {m for g in patch["groups"] for m in g["members"]}
    for inst in patch["instances"]:
        if inst["id"] in feeding(patch) - grouped:
            inst["performance"] = {pid: True for pid in EVERY[inst["id"]]}


def nothing_marked(patch):
    for inst in patch["instances"]:
        inst["performance"] = {pid: False for pid in EVERY.get(inst["id"], ())}


def more_sources(patch):
    """The Matrix with a 26th to 40th input wired: more than the grid's 25."""
    wires = [w for w in patch["wires"] if w["to"][0] == MATRIX]
    taken = {w["to"][1] for w in wires}
    free = [f"input{n}" for n in range(1, 41) if f"input{n}" not in taken]
    patch["wires"] += [{"from": list(wires[k % len(wires)]["from"]), "to": [MATRIX, port]} for k, port in enumerate(free)]


PATCHES = {"the instrument": lambda patch: None, "everything marked": everything_marked, "nothing marked": nothing_marked,
           "40 sources": more_sources}
EVERY = {}


def feeding(patch):
    return {w["from"][0] for w in patch["wires"] if w["to"][0] == MATRIX}


@pytest.fixture(scope="module")
def layouts(ctx):  # noqa: F811
    """{which patch: (its patch as the host has it, its instances, {whether it is on: the layout's tree})}."""
    out = {}
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        EVERY.update({iid: [p.id for p in inst.manifest.parameters if not p.hidden] for iid, inst in h.graph.instances.items()})
    for which, change in PATCHES.items():
        patch = copy.deepcopy(bundled.read(NAME))
        change(patch)
        with host(ctx) as h:
            h.load_patch(patch)
            made = {}
            for on in (False, True):
                with pytest.MonkeyPatch.context() as m:
                    m.setattr(source_panel, "ON", on)
                    made[on] = touchosc_export.xml_for_patch(h.patch(), h.graph.instances)[0]
            out[which] = h.patch(), dict(h.graph.instances), made
    return out


def name(n):
    return layout_tree._name(n)


def kind(n):
    return layout_tree._TYPES[n[1]]


def walk(n):
    yield n
    for c in n[5]:
        yield from walk(c)


def source_page(xml):
    """The Source panel's page: the group whose children pick the Matrix's sources."""
    return page_of(touchosc_wire.tree(xml))


def page_of(tree):
    return next(n for n in walk(tree) if any((layout_tree._prop(c, "script") or "").startswith(touchosc_export.NEST_BUTTON_SCRIPT) for c in n[5]))


def panels(page):
    return [c for c in page[5] if re.search(r"_panel\d+$", name(c))]


def routes(page):
    """{input: (panel, its target)} of ROUTED_SCRIPT's tag."""
    tag = layout_tree._prop(next(c for c in page[5] if name(c).endswith("_routed")), "tag")
    return {int(words[0]): (words[1], int(words[2])) for words in map(str.split, tag.split("\n")[1:])}


def addresses(page):
    """What the page plays and hears: (each message's address, whether it sends it), and each address a script has in its tag."""
    out = {(a.lower(), sends) for n in walk(page) for a, sends, _ in layout_tree._messages(n)}
    return out | {(a.lower(), "tag") for n in walk(page) for a in re.findall(r"/lumensynth/[\w./]+", layout_tree._prop(n, "tag") or "")}


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def test_it_is_off_and_with_it_off_no_part_of_it_runs(layouts, monkeypatch):
    assert source_panel.ON is False
    used = [f for folder in ("lumensynth", "tools") for f in os.listdir(os.path.join(ROOT, folder)) if f.endswith(".py")
            and "source_panel.ON" in open(os.path.join(ROOT, folder, f), encoding="utf-8").read()]
    assert used == []                                       # nothing shipped turns it on
    monkeypatch.setattr(source_panel, "nodes", None)
    patch, instances, made = layouts["the instrument"]
    assert touchosc_export.xml_for_patch(patch, instances)[0] == made[False]
    assert "_routed" not in made[False] and "_routed" in made[True]


@pytest.mark.parametrize("which", PATCHES)
def test_everything_played_and_heard_today_still_is(layouts, which):
    _, _, made = layouts[which]
    was, now = (addresses(source_page(made[on])) for on in (False, True))
    named = {(f"/lumensynth/{MATRIX}/inputs/labels", "tag")}      # today's popout's heading, the source's name: a block's is its own
    assert len(was) > 30 and was - now <= named


def test_only_the_source_panel_differs(layouts):
    _, _, made = layouts["the instrument"]
    was, now = (touchosc_wire.tree(made[on]) for on in (False, True))
    page = name(source_page(made[True]))

    def rest(n):
        return [n[:5], [rest(c) for c in n[5] if name(c) != page]]
    assert rest(was) == rest(now)


@pytest.mark.parametrize("which", PATCHES)
def test_nothing_overlaps_or_leaves_its_group_and_every_target_can_be_touched(layouts, which):
    _, _, made = layouts[which]
    page, seen = source_page(made[True]), 0
    for group in [page, *(g for p in panels(page) for g in walk(p) if kind(g) == "GROUP")]:
        width, height = layout_tree._frame(group)[2:]
        kids = [n for n in group[5] if kind(n) in TOUCHED and not BEHIND.search(name(n))]
        if group is page:                                   # one at a time, where the page keeps the room for them
            kids += panels(page)[:1]
            assert len({tuple(layout_tree._frame(p)) for p in panels(page)}) == 1
        frames = {name(n): layout_tree._frame(n) for n in kids}
        for n, (x, y, w, h) in frames.items():
            assert x >= 0 and y >= 0 and x + w <= width and y + h <= height, n
        names = sorted(frames)
        clashes = [(a, b) for i, a in enumerate(names) for b in names[:i] if overlap(frames[a], frames[b])]
        assert clashes == [], name(group)
        for n in kids:
            if kind(n) != "GROUP" and layout_tree._prop(n, "interactive", True):
                _, _, w, h = frames[name(n)]
                steps = layout_tree._prop(n, "steps") if kind(n) == "RADIO" else 1
                least = 44 if kind(n) in ("BUTTON", "RADIO") and "_up" not in name(n) and "_down" not in name(n) else 20
                across = kind(n) == "RADIO" and layout_tree._across(n)
                assert w / (steps if across else 1) >= least and h >= least, (name(n), w, h, steps)
                seen += 1
    assert seen > 40


@pytest.mark.parametrize("which", PATCHES)
def test_each_source_has_what_is_marked_and_sources_alike_share_a_panel(layouts, which):
    """Each marked parameter of a module is on its panel, or in a popout there, as the block for its input."""
    patch, instances, made = layouts[which]
    page = source_page(made[True])
    by_name, at = {name(p): p for p in panels(page)}, routes(page)
    grouped = {m for g in patch["groups"] for m in g["members"]}
    for port, (iid, _) in instances[MATRIX].wires.items():
        number = next(p.number for p in instances[MATRIX].manifest.inputs if p.id == port)
        inst = instances[iid]
        marked = [p for p in map(inst.manifest.parameter, touchosc_export._marked(inst)) if p.type in touchosc_export.CONTROLS and not p.takes]
        if iid in grouped or not marked:
            continue
        panel, _ = at[number]
        text = " ".join([a for n in walk(by_name[panel]) for a, _, _ in layout_tree._messages(n)]
                        + [layout_tree._prop(n, "tag") or "" for n in walk(by_name[panel])])
        missing = [p.id for p in marked if not re.search(rf"/lumensynth/{iid}/{re.escape(p.id)}\b", text)]
        assert missing == [], iid
    clips = {at[p.number][0] for p in instances[MATRIX].manifest.inputs
             if instances[MATRIX].wires.get(p.id, [""])[0].startswith("clip")}
    assert len(clips) == 1                                  # five clips, one set of controls


def test_a_source_of_few_marks_has_more_of_its_own_controls_where_there_is_room(layouts):
    _, instances, made = layouts["the instrument"]
    page = source_page(made[True])
    at = routes(page)
    clip = next(p.number for p in instances[MATRIX].manifest.inputs if instances[MATRIX].wires.get(p.id, [""])[0] == "clip1")
    panel = next(p for p in panels(page) if name(p) == at[clip][0])
    played = [n for n in panel[5] if kind(n) in TOUCHED]
    assert len(played) > 12                                 # today's are three
    assert {f"{name(panel)}_{key}" for key in ("speed", "scrub", "volume", "play", "pause", "loop")} <= {name(n) for n in panel[5]}


def test_the_top_bars_popout_has_room_for_every_panel(layouts):
    """BAR_SCRIPT pops a page out from under the bar down to the levels; one that is taller opens the full page."""
    for _, _, made in layouts.values():
        for panel in panels(source_page(made[True])):
            _, _, _, h = layout_tree._frame(panel)
            assert touchosc_export.TOP_H + touchosc_export.MARGIN + h <= touchosc_export.LEVEL_Y - touchosc_export.GAP
            assert not re.search(r"_in|_salvo|_filterset", name(panel).partition("_")[2])


def test_a_page_the_user_edited_stays_as_it_was_and_another_pages_edits_leave_the_panel(layouts, monkeypatch):
    patch, instances, made = layouts["the instrument"]
    doc = layout_tree.from_tree(touchosc_wire.tree(made[False]))
    monkeypatch.setattr(source_panel, "ON", True)

    def with_edited(source):
        section = copy.deepcopy(doc)
        next(p for p in section["pages"] if p["source"] == source)["ownership"] = controller_layout.EDITED
        return {**patch, controller_layout.FIELD: controller_layout.stored(section)}
    assert touchosc_export.xml_for_patch(with_edited(f"nest:{MATRIX}"), instances)[0] == made[False]
    other = with_edited("perform")
    xml = touchosc_export.xml_for_patch(other, instances)[0]
    assert xml == made[True]
    tree = touchosc_wire.tree(xml)
    layout_tree.arrange(tree, other[controller_layout.FIELD])
    assert len(panels(page_of(tree))) == len(panels(source_page(xml)))
