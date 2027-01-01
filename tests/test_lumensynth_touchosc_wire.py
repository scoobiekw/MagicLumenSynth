"""A TouchOSC layout as TouchOSC's editor sends it over the network (scoobiekw/MagicLumenSynth#583,
touchosc_wire.py), against a capture of the editor serving our own exported layout to an iPad
(2026-12-16; tests/touchosc_capture/):

- nodes.xml: some of that layout's nodes as our .tosc XML had them (their children left out), one
  or more of each type, and nodes.msgpack: the same nodes as the editor sent them;
- update_0141.bin: a "u" message the editor sent as a label was moved, whole.

The instrument's whole layout, read both ways, is checked in test_lumensynth_touchosc.py (it needs
a Host)."""
import gc
import os
import sys
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import touchosc_wire as wire  # noqa: E402

CAPTURE = os.path.join(ROOT, "tests", "touchosc_capture")


def read(name):
    with open(os.path.join(CAPTURE, name), "rb") as f:
        return f.read()


def captured_pairs():
    xml_nodes = ET.fromstring(read("nodes.xml")).findall("node")
    sent = wire.unpack(read("nodes.msgpack"))
    assert len(xml_nodes) == len(sent) > 0
    return list(zip(xml_nodes, sent))


def as_layout(el):
    return b"<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + ET.tostring(el) + b"</lexml>"


def test_each_node_is_what_the_editor_sent_byte_for_byte():
    pairs = captured_pairs()
    assert {sent[1] for _, sent in pairs} == {0, 1, 2, 4, 5, 6, 9, 100}     # every type we export
    for el, sent in pairs:
        ours = wire.tree(as_layout(el))
        assert ours == sent, el.get("type")
        assert wire.node(ours) == wire.pack(sent)


def test_an_update_message_reads_and_packs_back_byte_for_byte():
    u = read("update_0141.bin")
    assert u[:1] == b"u"
    n = wire.unpack(u[1:])
    assert n[1] == wire.TYPES["LABEL"] and n[5] == []
    assert dict((p[1], p[2]) for p in n[2])["name"] == "sources_take_label"
    assert n[3][0][3] == "Source matrix · Take"           # the editor sent the "·" whole
    assert wire.node(n) == u[1:]


def test_a_document_is_lx_its_version_the_root_and_no_includes():
    el = captured_pairs()[0][0]
    root = wire.tree(as_layout(el))
    assert wire.unpack(wire.document(root)) == ["lx", 5, root, []]


def test_what_the_xml_leaves_out_comes_at_the_editors_defaults_in_key_order():
    xml = ("<lexml version='3'><node ID='a' type='LABEL'><properties>"
           "<property type='s'><key>name</key><value>n</value></property>"
           "<property type='r'><key>frame</key><value><x>1</x><y>2</y><w>3</w><h>4</h></value></property>"
           "<property type='b'><key>background</key><value>0</value></property>"
           "<property type='c'><key>color</key><value><r>1</r><g>0</g><b>0</b><a>1</a></value></property>"
           "<property type='b'><key>interactive</key><value>0</value></property>"
           "<property type='i'><key>textSize</key><value>14</value></property>"
           "</properties><values><value><key>text</key><locked>0</locked><lockedDefaultCurrent>0</lockedDefaultCurrent>"
           "<default>Hi</default><defaultPull>0</defaultPull></value></values><messages/></node></lexml>")
    n = wire.tree(xml)
    props = {p[1]: p for p in n[2]}
    assert [p[1] for p in n[2]] == sorted(props) == sorted(key for _, key, _ in wire.DEFAULTS["LABEL"])
    assert props["textColor"] == ["c", "textColor", [1.0, 1.0, 1.0, 1.0]] and props["textSize"][2] == 14
    assert props["frame"] == ["r", "frame", [1.0, 2.0, 3.0, 4.0]]
    assert n[3] == [["text", False, False, "Hi", "Hi", 0], wire.TOUCH]
    assert n[4] == [[], [], [], []] and n[5] == []


def test_a_layout_is_read_a_piece_at_a_time_as_it_is_whole(monkeypatch):
    """In one call a big layout keeps every other thread from running (#894): pieces that split a tag
    and a character's bytes read the same, and what isn't a layout is still refused."""
    el = next(el for el, _ in captured_pairs() if el.get("type") == "LABEL")
    text = f"<lexml version='3'>{ET.tostring(el, encoding='unicode')}</lexml>".replace("<default />", "<default>Take · Auto</default>")
    whole, fed = wire.tree(text), []
    assert whole[3][0][3] == "Take · Auto"

    class Parser(ET.XMLParser):
        def feed(self, data):
            fed.append(len(data))
            super().feed(data)
    monkeypatch.setattr(wire.ET, "XMLParser", Parser)
    monkeypatch.setattr(wire, "PIECE", 1)
    assert wire.tree(text) == wire.tree(text.encode("utf-8")) == whole
    assert set(fed) == {1}
    for broken in ("", text[:-3], text + "<more/>"):
        with pytest.raises(ValueError, match="not a TouchOSC layout"):
            wire.tree(broken)
    assert gc.isenabled()                   # it waits while a layout is read, and no longer


@pytest.mark.parametrize("change, says", [
    (("type='LABEL'", "type='SPIRAL'"), "SPIRAL"),
    (("<key>textSize</key><value>14</value>", "<key>other</key><value>14</value>"), "textSize"),
    (("<messages/>", "<messages><midi/></messages>"), "midi"),
    (("<lexml version='3'>", "<other>"), "not a TouchOSC layout"),
])
def test_what_it_cant_serve_is_refused_saying_why(change, says):
    xml = ("<lexml version='3'><node ID='a' type='LABEL'><properties>"
           "<property type='s'><key>name</key><value>n</value></property>"
           "<property type='r'><key>frame</key><value><x>1</x><y>2</y><w>3</w><h>4</h></value></property>"
           "<property type='b'><key>background</key><value>0</value></property>"
           "<property type='c'><key>color</key><value><r>1</r><g>0</g><b>0</b><a>1</a></value></property>"
           "<property type='b'><key>interactive</key><value>0</value></property>"
           "<property type='i'><key>textSize</key><value>14</value></property>"
           "</properties><values/><messages/></node></lexml>")
    with pytest.raises(ValueError, match=says):
        wire.tree(xml.replace(*change))


@pytest.mark.parametrize("value", [
    None, True, False, 0, 127, 128, 255, 256, 65536, 2 ** 32, -1, -32, -33, -129, -40000, -2 ** 40,
    "", "a" * 31, "b" * 32, "c" * 256, "d" * 70000, "·", b"\x00\x01", b"x" * 300,
    [], list(range(15)), list(range(16)), list(range(70000)), [[1, [2, "x"]], None],
])
def test_messagepack_round_trips(value):
    assert wire.unpack(wire.pack(value)) == value


def test_floats_go_as_32_bits_and_ints_in_their_smallest_form():
    assert wire.pack(0.25) == b"\xca\x3e\x80\x00\x00"
    assert wire.pack(wire.Float(1.0)) == b"\xca\x3f\x80\x00\x00"
    assert wire.pack(5) == b"\x05" and wire.pack(200) == b"\xcc\xc8" and wire.pack(-1) == b"\xff"
    assert wire.pack(list(range(16)))[:3] == b"\xdc\x00\x10"
    with pytest.raises(ValueError):
        wire.unpack(b"\x91")                    # cut short
    with pytest.raises(ValueError):
        wire.unpack(b"\x01\x02")                # more after it


def test_changed_names_the_nodes_that_differ_or_none_when_the_shape_did():
    el = captured_pairs()[0][0]
    a = wire.tree(as_layout(el))
    root = ["r", 100, [], [], [], [a, ["b", 2, [["s", "name", "b"]], [], [], []]]]
    assert wire.changed(root, root) == []
    renamed = ["r", 100, [], [], [], [a, ["b", 2, [["s", "name", "c"]], [], [], []]]]
    assert wire.changed(root, renamed) == [renamed[5][1]]
    fewer = ["r", 100, [], [], [], [a]]
    assert wire.changed(root, fewer) is None
    swapped = ["r", 100, [], [], [], list(reversed(root[5]))]
    assert wire.changed(root, swapped) is None


# --- a tree written back as a .tosc's XML (scoobiekw/MagicLumenSynth#838)

def test_each_node_the_editor_sent_is_written_as_xml_that_reads_back_the_same():
    for _, sent in captured_pairs():
        assert wire.tree(wire.xml(sent)) == sent


def test_a_made_up_tree_is_written_as_the_tosc_xml_touchosc_reads():
    """A group holding a fader and a label, with what XML makes awkward: a script that closes a
    CDATA section, an ampersand, a text over several lines, a frame off the whole points, a colour
    32 bits don't hold exactly, a message that only receives and one on a second connection."""
    fader = ["f-1", wire.TYPES["FADER"],
             [["s", "name", "level & <gain>"], ["r", "frame", [8.5, 64, 48, 247.25]], ["c", "color", [0.08, 0.55, 1, 1]],
              ["i", "orientation", 1], ["s", "script", "if a[1]]>b then\n  x = 1\nend\n"], ["s", "tag", "one\ntwo  three"]],
             [["x", False, True, "0.25", "0.25", 0]],
             [[], [[True, True, True, False, False, "0000000001", [["x", 0], ["touch", 1]],
                    [[0, 3, "/lumensynth/a b/level", 0, 1]], [[1, 2, "x", 0.5, 2]]],
                   [False, False, True, True, False, "0000000010", [], [[0, 3, "/lumensynth/a/label", 0, 1]], []]], [], []],
             []]
    label = ["l-1", wire.TYPES["LABEL"],
             [["s", "name", "title"], ["r", "frame", [0, 0, 100, 20]], ["c", "color", [1, 1, 1, 1]], ["b", "background", False],
              ["b", "interactive", False], ["i", "textSize", 14]],
             [["text", False, False, "Side A · 1\nsecond line", "Side A · 1\nsecond line", 0]], [[], [], [], []], []]
    group = ["g-1", wire.TYPES["GROUP"],
             [["s", "name", "page"], ["r", "frame", [0, 0, 1024, 768]], ["b", "background", False]], [], [[], [], [], []],
             [fader, label]]
    text = wire.xml(group)
    root = ET.fromstring(text)
    assert root.tag == "lexml" and root.get("version") == "3" and text.startswith("<?xml version='1.0' encoding='UTF-8'?>")
    made = wire.tree(text)
    assert [n[0] for n in made[5]] == ["f-1", "l-1"] and made[1] == wire.TYPES["GROUP"]
    props = {p[1]: p[2] for p in made[5][0][2]}
    assert props["name"] == "level & <gain>" and props["script"] == "if a[1]]>b then\n  x = 1\nend\n"
    assert props["tag"] == "one\ntwo  three" and props["orientation"] == 1
    assert props["frame"] == [8.5, 64.0, 48.0, 247.25] and props["color"] == [wire.Float(v) for v in (0.08, 0.55, 1, 1)]
    assert made[5][0][3] == [["x", False, True, "0.25", "0.25", 0], wire.TOUCH]
    assert made[5][0][4] == fader[4] and made[5][1][3][0][3] == "Side A · 1\nsecond line"
    assert wire.tree(wire.xml(made)) == made                    # and again: nothing more is lost
    el = root.find("node/children/node")                       # as the export writes a node (touchosc_export.node)
    assert (el.get("ID"), el.get("type")) == ("f-1", "FADER")
    frame = el.find("properties/property[key='frame']")
    assert frame.get("type") == "r" and [frame.findtext(f"value/{k}") for k in "xywh"] == ["8.5", "64", "48", "247.25"]
    assert el.find("properties/property[key='color']").findtext("value/r") == "0.08"
    assert [m.findtext("connections") for m in el.findall("messages/osc")] == ["00001", "00010"]
    assert [(t.findtext("var"), t.findtext("condition")) for t in el.findall("messages/osc/triggers/trigger")] == [("x", "ANY"), ("touch", "RISE")]
    partial = el.find("messages/osc/arguments/partial")
    assert [partial.findtext(k) for k in ("type", "conversion", "value", "scaleMin", "scaleMax")] == ["VALUE", "FLOAT", "x", "0.5", "2"]


def test_a_node_of_a_type_not_known_here_is_not_written():
    with pytest.raises(ValueError, match="isn't known here"):
        wire.xml(["n", 42, [], [], [[], [], [], []], []])
