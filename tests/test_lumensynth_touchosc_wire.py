"""A TouchOSC layout as TouchOSC's editor sends it over the network (scoobiekw/MagicLumenSynth#583,
touchosc_wire.py), against a capture of the editor serving our own exported layout to an iPad
(2026-12-16; tests/touchosc_capture/):

- nodes.xml: some of that layout's nodes as our .tosc XML had them (their children left out), one
  or more of each type, and nodes.msgpack: the same nodes as the editor sent them;
- update_0141.bin: a "u" message the editor sent as a label was moved, whole.

The instrument's whole layout, read both ways, is checked in test_lumensynth_touchosc.py (it needs
a Host)."""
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
