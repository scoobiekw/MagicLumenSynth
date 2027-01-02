"""Short labels (scoobiekw/MagicLumenSynth#581): each instance's and Group's few characters for
TouchOSC, its name shortened until edited; editable in the page, the node graph and over OSC, a
step of Undo, saved in the patch and sent by feedback on a change, a rename and a sync."""
import copy
import os
import sys

import pytest

pytest.importorskip("moderngl")             # the package needs it, even for the tests without a GL context
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth import short_labels  # noqa: E402
from lumensynth.short_labels import shortened  # noqa: E402

# --- The name shortened (no GL context)


def test_a_name_that_fits_is_its_own_short_label():
    assert shortened("Plasma") == "Plasma"
    assert shortened("Spiral Bloom") == "Spiral Bloom"             # 12: the narrowest place holds it


def test_the_name_of_its_group_or_the_patch_in_front_goes():
    assert shortened("Performance instrument: A1 Colour", ("Performance instrument",)) == "A1 Colour"
    assert shortened("Side A feedback", ("Side A",)) == "Feedback"
    assert shortened("Side Arm", ("Side A",)) == "Side Arm"         # a word, not part of one
    assert shortened("LumenSynth - Spiral Bloom") == "Spiral Bloom"     # the bundled shaders' prefix


def test_a_prefix_leaving_only_a_number_stays():
    assert shortened("Mirror 1", ("Mirror",)) == "Mirror 1"
    assert shortened("Side A", ("Side A",)) == "Side A"             # nothing would be left


def test_a_long_name_is_cut_at_a_word_without_a_dangling_and():
    assert shortened("Composition pan and zoom") == "Composition"
    assert shortened("Pan and zooming") == "Pan"
    assert shortened("Rough surface") == "Rough"


def test_a_number_at_the_end_is_kept_and_one_in_the_middle_becomes_an_initial():
    assert shortened("UVC Camera 12") == "UVC 12"
    assert shortened("Source 1 colour grade") == "S1 colour"


def test_a_letter_at_the_end_is_kept_so_two_sides_read_apart():
    assert shortened("Projector side A") == "Projector A"
    assert shortened("Projector side B") == "Projector B"


def test_the_longest_prefix_in_front_goes_first_whatever_order_they_come_in():
    assert shortened("Side A FX loop preset", ("Side A", "Side A FX loop")) == "Preset"
    assert shortened("Show Side A feedback", ("Side A", "", "Show")) == "Feedback"


def test_one_long_word_is_kept_whole_up_to_twice_the_length():
    assert shortened("Kaleidoscopically") == "Kaleidoscopically"
    assert shortened("x" * 30) == "x" * 24


def test_what_a_groups_members_share_in_front_goes_too():
    patch = {"name": "Show", "instances": [{"id": "a", "name": "FX loop preset"}, {"id": "b", "name": "FX loop colour"}],
             "groups": [{"id": "g1", "name": "FX return", "members": ["a", "b"]}]}
    assert short_labels.in_patch(patch, "a") == "Preset"
    assert short_labels.in_patch(patch, "g1") == "FX return"


def test_an_effect_swapped_in_under_its_own_name_leaves_the_others_labels():
    names = {"a": "FX loop twirl", "b": "FX loop RGB shift", "c": "FX loop delay", "new": "Watercolor 1", "in": "FX in"}
    fx = [{"id": "fx", "name": "FX return", "members": list(names)}]
    found = short_labels.labels({i: (n, {}) for i, n in names.items()}, fx)
    assert [found[i] for i in names] == ["Twirl", "RGB shift", "Delay", "Watercolor 1", "FX in"]
    assert short_labels._shared(["FX loop twirl", "FX loop delay", "Wash", "Rim"]) == ""       # half isn't most
    assert shortened("Pattern A", ("Pattern",)) == "Pattern A"                                 # not a lone letter


def test_an_instance_in_no_group_drops_a_groups_name_it_starts_with():
    """A Bus router feeding a Group, named after it: "Side A source 1" reads "Source 1"."""
    patch = {"instances": [{"id": "pick", "name": "Side A source 1"}, {"id": "a", "name": "Side A black"}],
             "groups": [{"id": "side_a", "name": "Side A", "members": ["a"]}]}
    assert short_labels.in_patch(patch, "pick") == "Source 1"


def test_its_own_short_label_wins_and_is_kept_as_typed():
    patch = {"instances": [{"id": "a", "name": "Composition pan and zoom", "short_label": "Pan/zoom"}]}
    assert short_labels.in_patch(patch, "a") == "Pan/zoom"
    assert short_labels.text("  A1   Col ") == "A1 Col"
    assert short_labels.text("") is None and short_labels.text(None) is None
    with pytest.raises(ValueError):
        short_labels.text("x" * (short_labels.MOST + 1))
    with pytest.raises(ValueError):
        short_labels.text(3)


# --- Through the Host (GL)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from test_lumensynth_label_feedback import Listener  # noqa: E402

PATCH = {"format": 5, "name": "Show", "instances": [
    {"id": "fringes", "module": "interference", "name": "Moire fringes", "position": [300, 0]},
    {"id": "left", "module": "pattern", "name": "Moire left pattern", "position": [0, 0]},
    {"id": "right", "module": "pattern", "name": "Moire right pattern", "position": [0, 200]}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}
LEFT = "/lumensynth/left/short_label"
GROUP = "/lumensynth/group1/short_label"


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR], folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(PATCH))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"], "name": "Show: Moire"}])
        yield h


@pytest.fixture
def ctl():
    c = Listener()
    yield c
    c.close()


@pytest.fixture
def fb(host, ctl):
    f = OscFeedback(host, port=ctl.port)
    f.configure(host="127.0.0.1")
    f.sync()
    ctl.received()
    yield f
    f.close()


def fed(h):
    return dict(h.controls())


def left(h):
    return next(i for i in h.patch()["instances"] if i["id"] == "left")


def test_each_instance_and_group_has_one_from_the_start(host):
    got = fed(host)
    assert got[LEFT] == ["Left pattern"]                    # its Group's name ("Moire": its members share it) gone
    assert got["/lumensynth/fringes/short_label"] == ["Fringes"]
    assert got[GROUP] == ["Moire"]                          # the patch's name in front gone
    assert "short_label" not in left(host)                  # worked out, not kept: it follows a rename


def test_it_follows_a_rename_until_it_is_edited_then_stays(host):
    host.apply_edits([{"op": "rename", "id": "left", "name": "Moire deck one"}])
    assert fed(host)[LEFT] == ["Deck one"]
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L deck"}])
    assert fed(host)[LEFT] == ["L deck"] and left(host)["short_label"] == "L deck"
    host.apply_edits([{"op": "rename", "id": "left", "name": "Moire something else"}])
    assert fed(host)[LEFT] == ["L deck"]


def test_clearing_it_goes_back_to_the_name_shortened(host):
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"}])
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": ""}])
    assert fed(host)[LEFT] == ["Left pattern"] and "short_label" not in left(host)
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"}])
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": None}])
    assert fed(host)[LEFT] == ["Left pattern"]


def test_an_edit_is_a_step_of_undo(host):
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"}])
    assert host.history()["undo"] == "Change the short label of Moire left pattern"
    host.undo()
    assert fed(host)[LEFT] == ["Left pattern"]
    host.redo()
    assert fed(host)[LEFT] == ["L"]


def test_a_groups_short_label_is_edited_as_an_instances(host):
    host.apply_edits([{"op": "short_label", "id": "group1", "short_label": "Moir"}])
    assert fed(host)[GROUP] == ["Moir"] and host.patch()["groups"][0]["short_label"] == "Moir"
    host.undo()
    assert fed(host)[GROUP] == ["Moire"]


def test_one_too_long_or_not_text_is_refused_and_changes_nothing(host):
    for wrong in ("x" * (short_labels.MOST + 1), 5):
        with pytest.raises(ManifestError):
            host.apply_edits([{"op": "short_label", "id": "left", "short_label": wrong}])
    assert fed(host)[LEFT] == ["Left pattern"]


def test_it_is_saved_in_the_patch_and_loads_again(host):
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"},
                      {"op": "short_label", "id": "group1", "short_label": "M"}])
    saved = host.patch()
    host.load_patch(copy.deepcopy(saved))
    got = fed(host)
    assert got[LEFT] == ["L"] and got[GROUP] == ["M"]


def test_osc_sets_and_clears_it(host, fb):
    osc = OscServer(host, fb)
    osc.handle("/lumensynth/left/short_label", ["Lf"], sender="127.0.0.1")
    osc.handle("/lumensynth/group1/short_label", ["Grp"], sender="127.0.0.1")
    assert fed(host)[LEFT] == ["Lf"] and fed(host)[GROUP] == ["Grp"]
    osc.handle("/lumensynth/left/short_label", [""], sender="127.0.0.1")
    assert fed(host)[LEFT] == ["Left pattern"]
    host.undo()                                             # each message its own step
    assert fed(host)[LEFT] == ["Lf"]


def test_feedback_sends_it_on_a_change_a_rename_and_a_sync(host, ctl, fb):
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"}])
    assert ctl.received()[LEFT] == ["L"]
    host.apply_edits([{"op": "rename", "id": "right", "name": "Moire deck two"}])
    assert ctl.received()["/lumensynth/right/short_label"] == ["Deck two"]
    OscServer(host, fb).handle("/lumensynth/sync", [], sender="127.0.0.1")
    got = ctl.received()
    assert got[LEFT] == ["L"] and got[GROUP] == ["Moire"]


def test_a_swap_keeps_the_groups_own_short_label(host):
    host.apply_edits([{"op": "short_label", "id": "group1", "short_label": "Mo"}])
    host.group_library.save("Wide", group_library.from_patch(host.patch(), "group1", "Wide"))
    host.swap_group("group1", "Wide")
    assert fed(host)[GROUP] == ["Mo"]


def test_the_node_graph_shows_each_boxs_short_label_and_whether_it_was_edited(host):
    host.apply_edits([{"op": "short_label", "id": "left", "short_label": "L"}])
    got = node_graph.describe(host)
    boxes = {b["id"]: b for b in got["instances"]}
    assert (boxes["left"]["short_label"], boxes["left"]["short_label_own"]) == ("L", True)
    assert (boxes["right"]["short_label"], boxes["right"]["short_label_own"]) == ("Right", False)      # 13 characters: cut at a word
    assert (got["groups"][0]["short_label"], got["groups"][0]["short_label_own"]) == ("Moire", False)


def test_a_controller_echoing_it_back_leaves_it_following_the_name(host, fb):
    OscServer(host, fb).handle("/lumensynth/left/short_label", ["Left pattern"], sender="127.0.0.1")
    assert "short_label" not in left(host) and host.history()["undo"] != "Change the short label of Moire left pattern"
    host.apply_edits([{"op": "rename", "id": "left", "name": "Moire deck"}])
    assert fed(host)[LEFT] == ["Deck"]


def test_a_name_and_short_label_changed_together_are_one_rename(host):
    host.apply_edits([{"op": "rename", "id": "left", "name": "Moire deck"},
                      {"op": "short_label", "id": "left", "short_label": "Dk"}])
    assert host.history()["undo"] == "Rename Moire left pattern"


def test_a_groups_own_short_label_goes_to_the_library_and_back(host):
    host.apply_edits([{"op": "short_label", "id": "group1", "short_label": "Mo"}])
    doc = group_library.from_patch(host.patch(), "group1", "Wide")
    edits, _ = group_library.place_edits(host.patch(), doc, name="Wide")
    host.apply_edits(edits)
    placed = [g for g in host.patch()["groups"] if g["id"] != "group1"]
    assert [g.get("short_label") for g in placed] == ["Mo"]


def test_a_swap_keeps_the_groups_short_label_not_the_librarys(host):
    host.apply_edits([{"op": "short_label", "id": "group1", "short_label": "Lib"}])
    host.group_library.save("Wide", group_library.from_patch(host.patch(), "group1", "Wide"))
    host.apply_edits([{"op": "short_label", "id": "group1", "short_label": ""}])
    host.swap_group("group1", "Wide")
    assert fed(host)[GROUP] == ["Moire"] and "short_label" not in host.patch()["groups"][0]


def test_they_are_worked_out_once_and_again_only_after_a_change_that_reaches_them(host):
    """Host.short_labels: the kept ones are always what a fresh look gives, and a frame or a fader makes none."""
    def fresh():
        patch = host.patch()
        return short_labels.labels(short_labels.of_patch(patch), patch.get("groups") or [], patch.get("name"))

    kept = host.short_labels()
    assert kept == fresh() and {"left", "right", "fringes", "group1"} <= set(kept)
    host.run_frame()
    assert host.apply_control_message("/lumensynth/left/spacing", [0.07])
    host.run_frame()
    assert host.short_labels() is kept
    for change in (lambda: host.apply_edits([{"op": "rename", "id": "left", "name": "Show: Moire grid"}]),
                   lambda: host.apply_edits([{"op": short_labels.OP, "id": "left", short_labels.FIELD: "Mine"}]),
                   lambda: host.apply_control_message(LEFT, ["Theirs"]),
                   lambda: host.apply_edits([{"op": "undo"}]),
                   lambda: host.apply_edits([{"op": "undo"}]),
                   lambda: host.apply_edits([{"op": "undo"}]),
                   lambda: host.apply_edits([{"op": "redo"}]),
                   lambda: host.apply_control_message(GROUP, ["Waves"]),
                   lambda: host.rename_instance("left", "west"),
                   lambda: host.apply_edits([{"op": "remove_instance", "id": "west"}]),
                   lambda: host.load_patch(copy.deepcopy(PATCH))):
        change()
        host.run_frame()
        assert host.short_labels() == fresh()
        assert host.short_labels() is not kept
        kept = host.short_labels()
