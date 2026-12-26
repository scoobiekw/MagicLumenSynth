"""What the app shows and what its addresses say are both American from 0.4 on, so a performer finds
the address they read: `center_x` shows "center x", in modules, bundled patches and tips alike."""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import bundled  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

BRITISH = re.compile("colour|centre|grey|analyser|favourite", re.I)


def test_a_modules_ids_labels_and_tips_are_american():
    registry = Registry()
    for m in map(registry.get, registry.ids()):
        assert not BRITISH.search(f"{m.id} {m.name}"), m.id
        for p in m.parameters:
            assert not BRITISH.search(" ".join([p.id, p.name or "", p.tip or "", p.group or "", *(p.choices or ())])), f"{m.id} {p.id}"


def test_a_bundled_patchs_ids_and_names_are_american():
    for name in bundled.names():
        patch = bundled.read(name)
        assert not BRITISH.search(name + bundled.about(name)["description"]), name
        for thing in [*patch["instances"], *patch.get("groups", []), *(c for g in patch.get("groups", []) for c in g.get("controls", []))]:
            assert not BRITISH.search(f"{thing['id']} {thing.get('name') or ''}"), f"{name}: {thing['id']}"


def test_the_shaders_a_bundled_patch_carries_are_described_in_american():
    """A tooltip shows a carried shader's DESCRIPTION; its code may say what it likes."""
    for name in bundled.names():
        for shader in (e for versions in (bundled.read(name).get("shaders") or {}).values() for e in versions.values()):
            told = re.findall(r'"DESCRIPTION"\s*:\s*("(?:[^"\\]|\\.)*")', shader["text"])
            assert not [t for t in told if BRITISH.search(json.loads(t))], f"{name}: {shader['name']}"


def test_the_group_librarys_own_groups_are_american():
    assert not BRITISH.search(json.dumps(group_library.BUILT_IN))
