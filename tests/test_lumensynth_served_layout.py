"""The TouchOSC layout as served (#721, served_layout.py), without sockets: made once as its signature
changes, versioned, a whole layout or the nodes that changed for each client, labels retexted, and a
layout that fails tried again only once the patch changes or later."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lumensynth import served_layout  # noqa: E402
from lumensynth import touchosc_wire as wire  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from lumensynth.served_layout import Updates  # noqa: E402
from lumensynth.served_layout import Whole  # noqa: E402
from test_lumensynth_touchosc_serve import Layout  # noqa: E402
from test_lumensynth_touchosc_serve import group  # noqa: E402
from test_lumensynth_touchosc_serve import label  # noqa: E402
from test_lumensynth_touchosc_serve import layout  # noqa: E402


def script_of(n):
    return next(p[2] for p in n[2] if p[1] == "script")


def served(*labels):
    lay = Layout(layout(*labels))
    return ServedLayout(lay.make, lambda: lay.sig), lay


def test_the_tree_generated_is_kept_while_what_it_is_made_of_is_the_same_unless_forced():
    lay, arranged = Layout(layout(label("a", "One"))), [0]

    def arrange(root):
        root[5][0][3][:] = [[v[0], v[1], v[2], f"{v[3]} {arranged[0]}", *v[4:]] if v[0] == "text" else v for v in root[5][0][3]]
    s = ServedLayout(lay.make, lambda: (lay.sig, arranged[0]), arrange=arrange, generated=lambda sig: sig[:-1])
    text = lambda: next(v[3] for v in s.root[5][0][3] if v[0] == "text")        # noqa: E731
    s.refresh()
    for arranged[0] in (1, 2):
        assert s.refresh() and lay.made == 1 and text() == f"One {arranged[0]}"         # a copy each time, not the last arranged
    lay.set(layout(label("a", "Two")))
    assert s.refresh() and lay.made == 2 and text() == "Two 2"
    s.refresh(force=True)               # the editor starts: nothing kept, whatever the signature missed
    assert lay.made == 3


def test_nothing_is_due_before_there_is_a_layout():
    s = ServedLayout(lambda: None)
    assert not s.refresh() and s.since(None) is None and s.root is None


def test_the_first_layout_is_whole_and_a_client_that_has_it_is_due_nothing():
    s, lay = served(label("a", "One"), label("b", "Two"))
    assert s.refresh()
    due = s.since(None)
    assert isinstance(due, Whole) and due.version == s.version == s.base == 1
    assert [c[0] for c in due.root[5]] == ["a", "b"]
    assert s.since(1) is None
    assert not s.refresh() and lay.made == 1                    # the signature is the same: not made again


def test_a_label_renamed_is_an_update_of_that_label_alone_its_text_set_by_a_script():
    s, lay = served(label("a", "One"), label("b", "Two"))
    s.refresh()
    lay.set(layout(label("a", "One"), label("b", "Deux")))
    assert s.refresh()
    due = s.since(1)
    assert isinstance(due, Updates) and due.version == 2
    ((version, (node,)),) = due.changes
    assert version == 2 and node[0] == "b" and script_of(node) == wire.text_script("Deux")
    assert s.retexted == {"b"}
    assert isinstance(s.since(None), Whole) and s.since(None).version == 2      # one new to it: the whole
    lay.set(layout(label("a", "Uno"), label("b", "Deux")))
    s.refresh()
    assert [v for v, _ in s.since(1).changes] == [2, 3]                          # every update it hasn't had
    assert [v for v, _ in s.since(2).changes] == [3]


def test_a_control_added_or_a_group_changed_is_the_whole_layout_again():
    s, lay = served(group("page", label("a", "One")), label("b", "Two"))
    s.refresh()
    lay.set(layout(group("page", label("a", "One"), label("c", "Three")), label("b", "Two")))
    s.refresh()
    assert s.base == 2 and s.changes == [] and isinstance(s.since(1), Whole)
    lay.set(layout(group("page", label("a", "One"), label("c", "Three")), label("b", "Two"), label("d", "Four")))
    s.refresh()
    assert isinstance(s.since(2), Whole) and s.since(2).version == 3


def test_more_changes_than_max_updates_is_the_whole_layout(monkeypatch):
    monkeypatch.setattr(served_layout, "MAX_UPDATES", 1)
    s, lay = served(label("a", "One"), label("b", "Two"))
    s.refresh()
    lay.set(layout(label("a", "Uno"), label("b", "Dos")))
    s.refresh()
    assert s.base == 2 and isinstance(s.since(1), Whole)


def test_a_version_of_another_run_or_from_before_the_whole_layout_gets_the_whole():
    s, lay = served(label("a", "One"))
    s.refresh()
    assert isinstance(s.since(1, epoch="another run"), Whole)
    assert s.since(1, epoch=s.epoch) is None
    assert isinstance(s.since(-1), Whole) and isinstance(s.since(99), Whole) and isinstance(s.since(True), Whole)


def test_listeners_hear_each_version_made_and_a_failing_one_doesnt_stop_it():
    s, lay = served(label("a", "One"))
    heard = []
    s.listeners += [lambda v: 1 / 0, heard.append]
    s.refresh()
    s.refresh(force=True)                                       # made again, nothing changed: no version
    lay.set(layout(label("a", "Uno")))
    s.refresh()
    assert heard == [1, 2]


def test_a_label_with_a_script_of_its_own_keeps_it():
    """A label that follows the host's names has its own script (LABEL_SCRIPT): that one shows its
    text, and isn't replaced."""
    own = label("a", "One").replace("<property type='i'>", "<property type='s'><key>script</key><value>-- mine</value></property><property type='i'>")
    s, lay = served(own, label("b", "Two"))
    s.refresh()
    lay.set(layout(own.replace("One", "Uno"), label("b", "Dos")))
    s.refresh()
    a, b = s.root[5]
    assert script_of(a) == "-- mine" and script_of(b) == wire.text_script("Dos")
    assert s.retexted == {"b"}


def test_a_label_that_followed_a_name_in_the_patch_before_is_retexted_too():
    """The starter patch's tab "Router A" follows that Router's name by a script; another patch's
    tile with the same id, Cam 1, has none, and showed "Router A" still."""
    follows = label("tab", "Router A").replace("</properties>", "<property type='s'><key>script</key><value>-- follows</value></property></properties>")
    s, lay = served(follows, label("same", "One"))
    s.refresh()
    lay.set(layout(label("tab", "Cam 1"), label("same", "One")))
    s.refresh()
    tab, same = s.root[5]
    assert script_of(tab) == wire.text_script("Cam 1") and script_of(same) == ""


def test_a_layout_that_fails_is_made_again_only_once_the_patch_changes_or_later():
    """Making a layout that fails (a node the wire format can't send) logged and returned, and the
    watch made it again at every poll while an iPad was connected: enough to slow the frames."""
    now = [1000.0]
    lay = Layout("<lexml version='3'><node ID='root' type='NOPE'/></lexml>")
    s = ServedLayout(lay.make, lambda: lay.sig, clock=lambda: now[0])
    s.refresh()
    s.refresh()
    assert lay.made == 1 and "Can't make the TouchOSC layout" in s.error
    s.refresh(force=True)                       # a client's request: no more than the watch
    assert lay.made == 1
    now[0] += served_layout.RETRY + 1
    s.refresh()                                 # later: tried again
    assert lay.made == 2
    s.retry_now()                               # a server started again: tried again at once
    s.refresh()
    assert lay.made == 3
    lay.set(layout(label("a", "One")))
    s.refresh()
    assert lay.made == 4 and not s.error and s.root is not None


def test_the_layout_is_arranged_before_it_is_served_and_one_that_cant_be_is_served_as_generated():
    """scoobiekw/MagicLumenSynth#688: the patch's Layout document arranges the tree both
    controllers draw (layout_tree.arrange); its notes are kept, and it never fails the layout."""
    lay = Layout(layout(label("a", "One"), label("b", "Two")))

    def arrange(root):
        root[5][:] = [c for c in root[5] if c[0] != "b"]
        return ["b is gone"]
    s = ServedLayout(lay.make, lambda: lay.sig, arrange=arrange)
    assert s.refresh() and [c[0] for c in s.since(None).root[5]] == ["a"] and s.notes == ["b is gone"]

    def broken(root):
        del root[5][:]
        raise ValueError("not a Layout document")
    s = ServedLayout(lay.make, lambda: lay.sig, arrange=broken)
    assert s.refresh() and [c[0] for c in s.since(None).root[5]] == ["a", "b"]
    assert s.notes == ["The patch's controller layout can't be shown: not a Layout document"] and s.error == ""
