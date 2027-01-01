"""0.4 spells its names the American way (old_names.py): what says a name of 0.3 still works, and with
"Use 0.3 and earlier OSC addresses" on, what goes out has the old ones."""
import json
import os
import re
import socket
import sys
import time
import types
import urllib.request
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import old_names  # noqa: E402
from lumensynth import oscquery  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.midimap import MidiMap  # noqa: E402
from lumensynth.old_names import Names  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402
from lumensynth.params import Values  # noqa: E402
from lumensynth.presets import Presets  # noqa: E402
from test_lumensynth_app import OPEN_TIMEOUT  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

BRITISH = re.compile("colour|centre|analyser|grey")
SIZE = (64, 36)
OLD = {"format": 1, "instances": [                  # a patch as 0.3 wrote it
    {"id": "fan", "module": "kaleidoscope", "version": "0.1.0", "name": "Fan", "params": {"centre_x": 0.25},
     "performance": {"centre_y": True}, "on_controller": {"centre_x": False}},
    {"id": "wedge", "module": "polarizer", "version": "0.1.0", "name": "Wedge", "params": {"analyser_angle": 30},
     "mods": {"analyser_angle": {"shape": "sine"}}},
    {"id": "map", "module": "colour_map", "version": "0.1.0", "name": "Map", "params": {"ramp": "custom", "colour_a": "#112233"}},
    {"id": "mix", "module": "mixer", "name": "Mix", "params": {"curve": "ease_centre"}},
    {"id": "wash", "module": "watercolour", "version": "0.1.0", "name": "Wash"}],
    "wires": [{"from": ["map", "picture"], "to": ["wedge", "analyser_angle"]}],
    "groups": [{"id": "side", "name": "Side", "members": ["fan", "mix"], "ports": [], "controls": [
        {"id": "across", "name": "Across", "param": ["fan", "centre_x"]}, {"id": "curve", "name": "Curve", "param": ["mix", "curve"]}]}],
    "perform": [{"param": ["map", "line_colour"]}]}


def latest(patch):
    """`patch` with each instance at the version its module has now (what 0.3.29 pinned)."""
    registry, patch = Registry(), json.loads(json.dumps(patch))
    for i in patch["instances"]:
        i["version"] = registry.get(i["module"]).version
    return patch


@pytest.fixture
def host(ctx):
    h = Host(SIZE, ctx=ctx)
    h.load_patch(latest(OLD))
    yield h
    h.release()


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


def sent(host):
    return dict(host.controls())


def test_every_name_the_app_has_is_american_and_each_old_one_is_taken():
    registry = Registry()
    for module in registry.ids():
        for m in registry._modules[module].values():        # every version
            says = [m.id, m.name, *(p.id for p in m.parameters), *(p.name or "" for p in m.parameters),
                    *(c for p in m.parameters for c in p.choices or ())]
            assert not [s for s in says if BRITISH.search(s.lower())], m.id
    assert registry.get("colour_map", "0.1.0").id == "color_map" and registry.get("watercolour").id == "watercolor"
    assert registry.get("twirl").parameter("centre_x").id == "center_x"


def test_a_patch_from_0_3_opens_with_all_it_says(host):
    patch = host.patch()
    assert not BRITISH.search(json.dumps(patch))
    by = {i["id"]: i for i in patch["instances"]}
    assert by["fan"]["params"]["center_x"] == 0.25 and by["fan"]["performance"] == {"center_y": True}
    assert by["wedge"]["params"]["analyzer_angle"] == 30 and "analyzer_angle" in by["wedge"]["mods"]
    assert (by["map"]["module"], by["map"]["params"]["color_a"]) == ("color_map", "#112233")
    assert by["mix"]["params"]["curve"] == "ease_center" and by["wash"]["module"] == "watercolor"
    assert patch["wires"][0]["to"] == ["wedge", "analyzer_angle"]
    assert patch["groups"][0]["controls"][0]["param"] == ["fan", "center_x"]
    assert patch["perform"][0]["param"] == ["map", "line_color"]
    assert sent(host)["/lumensynth/side/across"] == [0.25]          # the Control follows its parameter


def test_a_parameter_kept_off_the_controller_in_0_3_can_be_put_back(host):
    fan = next(i for i in host.patch()["instances"] if i["id"] == "fan")
    assert fan["on_controller"] == {"center_x": False}
    host.apply_edits([{"op": "on_controller", "param": ["fan", "center_x"], "shown": True}])
    assert "on_controller" not in next(i for i in host.patch()["instances"] if i["id"] == "fan")


def test_the_old_patch_itself_is_left_as_it_was(host):
    old = latest(OLD)
    kept = json.dumps(old)
    old_names.bring_up_to_date(old, host.registry)
    assert json.dumps(old) == kept
    new = host.patch()
    assert old_names.bring_up_to_date(new, host.registry) == new


def test_messages_to_old_addresses_and_with_old_choices_are_taken(host):
    for address, args in (("/lumensynth/fan/centre_y/norm", [0.75]), ("/lumensynth/map/line_colour", ["#010203"]),
                          ("/lumensynth/mix/curve", ["linear"]), ("/lumensynth/mix/curve", ["ease_centre"]),
                          ("/lumensynth/saved_colour/2", ["#040506"]), ("/lumensynth/fan/glide/centre_y", [2.0])):
        assert host.apply_control_message(address, args), address
    now = sent(host)
    assert now["/lumensynth/fan/center_y"] == [0.75] and now["/lumensynth/map/line_color"] == ["#010203"]
    assert now["/lumensynth/mix/curve"] == ["ease_center"] and now["/lumensynth/saved_color/2"] == ["#040506"]


def test_the_old_names_go_out_and_come_back_as_the_same_things(host):
    names = Names.of(host)
    assert names.address("/lumensynth/fan/center_x/norm") == "/lumensynth/fan/centre_x/norm"
    assert names.address("/lumensynth/fan/glide/center_x") == "/lumensynth/fan/glide/centre_x"
    assert names.address("/lumensynth/saved_color/3") == "/lumensynth/saved_colour/3"
    assert names.address("/lumensynth/fan/zoom") == "/lumensynth/fan/zoom" and names.address("/lumensynth") == "/lumensynth"
    host.apply_control_message("/lumensynth/mix/curve", ["ease_center"])
    assert names.message("/lumensynth/mix/curve", ["ease_center"])[1] == ["ease_centre"]
    assert names.message("/lumensynth/side/curve", ["ease_center"]) == ("/lumensynth/side/curve", ["ease_centre"])
    for address, args in host.controls():
        was, _ = names.message(address, args)
        found, again = host.resolve(address), host.resolve(was)
        assert (found is None) == (again is None), was
        assert found is None or found[1:] == again[1:] and found[0] is again[0], was


def test_oscquery_lists_the_old_names(host):
    flat, owners = oscquery.namespace(host, oscquery.libraries(host))
    old, old_owners = Names.of(host).tree(flat, owners)
    assert len(old) == len(flat) and all(n["FULL_PATH"] == p for p, n in old.items()) and set(old_owners) == set(owners)
    assert "/lumensynth/fan/centre_x" in old and "/lumensynth/fan/center_x" not in old and "/lumensynth/fan/glide/centre_x" in old
    curve = old["/lumensynth/mix/curve"]
    assert curve["VALUE"] == ["ease_centre"] and "ease_centre" in curve["RANGE"][0]["VALS"]
    assert flat["/lumensynth/mix/curve"]["VALUE"] == ["ease_center"]        # the tree itself unchanged


def test_a_bundled_patchs_instance_answers_to_its_old_id(ctx):
    h = Host(SIZE, ctx=ctx)
    try:
        h.load_patch(bundled.read("Kaleidoscope"))
        assert h.apply_control_message("/lumensynth/colour/saturation", [0.5])
        assert sent(h)["/lumensynth/color/saturation"] == [0.5]
        assert Names.of(h).address("/lumensynth/color/hue_shift") == "/lumensynth/colour/hue_shift"
        h.rename_instance("color", "tint")                  # the user's own name: no old one
        assert Names.of(h).address("/lumensynth/tint/hue_shift") == "/lumensynth/tint/hue_shift"
        assert not h.apply_control_message("/lumensynth/colour/hue_shift", [10.0])
    finally:
        h.release()


@pytest.fixture(scope="module")
def instrument(ctx):
    h = Host(SIZE, ctx=ctx)
    h.load_patch(json.loads(open(os.path.join(ROOT, "patches", "performance_instrument.json"), encoding="utf-8").read()))
    yield h
    h.release()


def test_the_layouts_addresses_follow_the_setting_as_a_file_and_as_served(instrument):
    names = Names.of(instrument)
    xml, _ = touchosc_export.xml_for_patch(instrument.patch(), dict(instrument.graph.instances))
    addresses = lambda text: set(re.findall(r"/lumensynth/[a-z0-9_]+/[a-z0-9_/]+", text))      # noqa: E731
    assert not [a for a in addresses(xml) if BRITISH.search(a)]
    old = names.xml(xml)
    assert {"/lumensynth/side_a_kaleido/centre_x/norm", "/lumensynth/saved_colour/1"} <= addresses(old)
    assert not [a for a in addresses(old) if re.search("center_|saved_color/", a)]
    assert touchosc_wire.tree(old) == names.node(touchosc_wire.tree(xml))
    assert names.text("names /lumensynth/side_a_edges/color_mode color input direction") == \
        "names /lumensynth/side_a_edges/colour_mode colour input direction"


def test_a_layout_document_from_0_3_keeps_its_edits(instrument):
    xml, _ = touchosc_export.xml_for_patch(instrument.patch(), dict(instrument.graph.instances))
    doc = controller_layout.stored(layout_tree.from_tree(touchosc_wire.tree(xml)))
    for page in doc["pages"]:
        page["ownership"] = "edited"
    now = json.dumps(doc)
    was = now.replace("center_", "centre_").replace("saved_color/", "saved_colour/")
    patch = instrument.patch()
    patch["controller_layout"] = json.loads(was)
    was_patch = json.loads(json.dumps(patch).replace("center_", "centre_"))
    got = old_names.bring_up_to_date(was_patch, instrument.registry)
    assert json.dumps(got["controller_layout"]) == now


def test_a_group_file_from_0_3_is_placed(host):
    doc = {"format": 1, "name": "Fan", "revision": 1, "instances": [
        {"id": "t", "module": "twirl", "version": Registry().get("twirl").version, "params": {"centre_x": 0.1}}], "wires": [],
        "group": {"name": "Fan", "ports": [], "controls": [{"id": "x", "name": "X", "param": ["t", "centre_x"]}]}}
    batch, _ = group_library.place_edits(host.patch(), doc)
    host.apply_edits(batch)
    record = next(g for g in host.patch()["groups"] if g["name"] == "Fan")
    assert record["controls"][0]["param"][1] == "center_x" and sent(host)[f"/lumensynth/{record['id']}/x"] == [0.1]


def test_midi_learned_in_0_3_drives_and_is_shown_at_the_name_now(host, tmp_path):
    mapping = {"target": "/lumensynth/fan/centre_x", "port": "usb_midi", "message": "cc", "channel": 1, "number": 7}
    (tmp_path / "midi_mappings.json").write_text(json.dumps({"format": 1, "mappings": [mapping]}), encoding="utf-8")
    m = MidiMap(host, str(tmp_path))
    assert [x["target"] for x in m.mappings()] == ["/lumensynth/fan/center_x"]
    m.message("usb_midi", 0xB0, 7, 127)
    assert sent(host)["/lumensynth/fan/center_x"] == [1.0]
    assert m.clear("/lumensynth/fan/center_x")              # by its name now
    assert not m.mappings()


def test_midi_keeps_two_boxes_apart_that_differ_only_in_spelling(ctx, tmp_path):
    kept = [{"target": f"/lumensynth/{i}/saturation", "port": "usb_midi", "message": "cc", "channel": 1, "number": n}
            for n, i in enumerate(("colour", "color"), 7)]
    (tmp_path / "midi_mappings.json").write_text(json.dumps({"format": 1, "mappings": kept}), encoding="utf-8")
    h = Host(SIZE, ctx=ctx)
    try:
        h.load_patch({"format": 1, "wires": [], "instances": [
            {"id": i, "module": "color", "version": Registry().get("color").version} for i in ("colour", "color")]})
        m = MidiMap(h, str(tmp_path))
        m.learn("/lumensynth/color/saturation")
        m.message("usb_midi", 0xB0, 20, 100)
        assert sorted((x["target"], x["number"]) for x in m.mappings()) == [
            ("/lumensynth/color/saturation", 20), ("/lumensynth/colour/saturation", 7)]
        assert m.clear("/lumensynth/colour/saturation") and len(m.mappings()) == 1
    finally:
        h.release()


def test_presets_of_a_respelled_module_are_copied_once(tmp_path):
    old = tmp_path / "presets" / "colour_map"
    old.mkdir(parents=True)
    (old / "Warm.json").write_text(json.dumps({"format": 1, "module": "colour_map", "params": {"colour_a": "#102030"}}), encoding="utf-8")
    kept = Presets(str(tmp_path))
    assert kept.names("color_map") == ["Default", "Warm"] and kept.modules() == ["color_map"] and old.exists()
    m = Registry().get("color_map")
    inst = types.SimpleNamespace(manifest=m, values=Values(m))
    kept.recall(inst, "Warm")
    assert inst.values.targets["color_a"] == "#102030"
    file = {"kind": "magiclumensynth-presets", "format": 1, "presets": {"colour_map": {"Cold": {"format": 1, "module": "colour_map", "params": {}}}}}
    assert kept.import_doc(file, ["color_map"])["imported"] == [{"module": "color_map", "name": "Cold", "as": "Cold"}]


def test_the_setting_is_off_until_it_is_ticked_and_is_kept(tmp_path):
    assert settings.read_osc_names(str(tmp_path)) == {"use_0_3": False}
    settings.write_osc_names(str(tmp_path), {"use_0_3": True})
    assert settings.read_osc_names(str(tmp_path)) == {"use_0_3": True}
    for wrong in ({"use_0_3": 1}, {"use": True}, []):
        with pytest.raises(ValueError):
            settings.check_osc_names(wrong)


def test_ticked_in_the_running_app_a_0_3_controller_follows_it_again(tmp_path):
    """File > Settings, at once: OSC feedback, OSCQuery and the exported layout, there and back."""
    needs_gl()
    tablet = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    a = App(tmp_path)
    try:
        tablet.bind(("127.0.0.1", a.feedback_port))
        tablet.settimeout(0.5)
        tablet.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 23)      # every value of a big patch, at once

        def heard(want, args=None):
            end = time.monotonic() + 20
            while time.monotonic() < end:
                try:
                    got = dict(parse_packet(tablet.recv(65536)))
                except socket.timeout:
                    continue
                if want in got and args in (None, list(got[want])):
                    return got
            raise AssertionError(f"never heard {want} {args or ''}")

        def tree():
            with urllib.request.urlopen(f"http://127.0.0.1:{a.oscquery_port}/", timeout=20) as r:
                return r.read().decode()

        def layout():
            return zlib.decompress(a.get("/touchosc/patch.tosc")[0]).decode()
        assert a.json("/api/settings")["osc_names"] == {"use_0_3": False}
        opened = a.post("/api/patch/open", {"name": "Performance instrument: two sides, a crossfader and mirrors", "bundled": True},
                        timeout=OPEN_TIMEOUT)
        assert opened["ok"], f"{opened['error']}; the app's log:\n{a.log()}"
        tablet.sendto(build_message("/lumensynth/side_a_kaleido/centre_x", 0.25), ("127.0.0.1", a.osc_port))
        heard("/lumensynth/side_a_kaleido/center_y")
        assert "side_a_kaleido/center_x" in layout() and "/lumensynth/side_a_kaleido/center_x" in tree()
        assert a.post("/api/settings", {"osc_names": {"use_0_3": True}})["osc_names"] == {"use_0_3": True}
        got = heard("/lumensynth/side_a_kaleido/centre_y")
        assert "/lumensynth/side_a_kaleido/center_y" not in got
        for text in (layout(), tree()):
            assert "side_a_kaleido/centre_x" in text and "side_a_kaleido/center_x" not in text
        a.post("/api/settings", {"osc_names": {"use_0_3": False}})
        heard("/lumensynth/side_a_kaleido/center_y")
        assert settings.read_osc_names(str(tmp_path)) == {"use_0_3": False}
    finally:
        a.close()
        tablet.close()


def test_a_bundled_patch_is_opened_by_its_old_name():
    assert bundled.read("Camera: a colour key") == bundled.read("Camera: a color key")
    assert bundled.about("Camera: a colour key")["guide"].endswith("/camera_color_key.md")
    with pytest.raises(KeyError):
        bundled.read("Camera: a colour lock")


def test_a_layout_document_keeps_a_parameter_that_only_ends_like_a_renamed_one():
    """The Color module's `amount` became `mix` long ago: a box `tint`'s tint_amount isn't it. A Key
    `key`'s key_colour is respelled once, in its address and in its widget's id."""
    texts = ["/lumensynth/tint/tint_amount", "/lumensynth/key/key_colour", "key_key_colour", "/lumensynth/key/key_colour/norm"]
    patch = {"instances": [{"id": "tint", "module": "color"}, {"id": "key", "module": "key"}], "controller_layout": {"pages": texts}}
    assert old_names.bring_up_to_date(patch, Registry())["controller_layout"]["pages"] == [
        "/lumensynth/tint/tint_amount", "/lumensynth/key/key_color", "key_key_color", "/lumensynth/key/key_color/norm"]
