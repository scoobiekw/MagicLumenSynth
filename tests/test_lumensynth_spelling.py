"""What the app shows for a thing with an OSC address is spelled as the address is (a `centre_x` shows
"centre x", `side_a_s1_color` "Side A source 1 color"), so a performer finds the address they read.
Text of no address (tips, headings, messages) is spelled the American way."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import bundled  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

WORDS = (("colour", "color"), ("centre", "center"), ("grey", "gray"), ("analyser", "analyzer"))


def other_way(shown, address):
    """The words `shown` spells the other way from `address`."""
    shown, address = shown.lower(), address.lower()
    return [(a, b) for pair in WORDS for a, b in (pair, pair[::-1])
            if a in address and b not in address and b in shown]


def test_a_modules_name_and_labels_are_spelled_as_its_addresses():
    registry = Registry()
    for m in map(registry.get, registry.ids()):
        assert not other_way(m.name, m.id), m.id
        for p in m.parameters:
            assert not other_way(p.name or p.id, p.id), f"{m.id} {p.id}"


def test_a_bundled_patchs_names_are_spelled_as_their_addresses():
    for name in bundled.names():
        patch = bundled.read(name)
        for i in patch["instances"]:
            assert not other_way(i.get("name") or "", i["id"]), f"{name}: {i['id']}"
        for g in patch.get("groups", []):
            for c in g.get("controls", []):
                assert not other_way(c.get("name") or "", c["id"]), f"{name}: {g['id']}/{c['id']}"


def test_a_tip_is_american_but_for_the_labels_it_names():
    registry = Registry()
    british = re.compile("|".join(b for b, _ in WORDS), re.I)
    for m in map(registry.get, registry.ids()):
        labels = " ".join([m.name, *(w for p in m.parameters for w in (p.id, *(p.choices or ())))]).lower()
        for p in m.parameters:
            strange = [w for w in british.findall(f"{p.tip} {p.group}") if w.lower() not in labels]
            assert not strange, f"{m.id} {p.id}: {strange}"
