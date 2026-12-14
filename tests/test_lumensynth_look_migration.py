"""Looks retired into the Group library (scoobiekw/MagicLumenSynth#246): the performer's saved
Looks, looks/<name>.json in the settings folder, are copied into the Group library's folder once,
on the first start that finds them; the looks folder is left as it was. Needs no GL."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import group_library  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth.rig import LOOKS  # noqa: E402


def a_look(folder, name, look=None):
    os.makedirs(folder / "looks", exist_ok=True)
    path = folder / "looks" / f"{name}.json"
    path.write_text(json.dumps(look or LOOKS["Rings"], indent=2), "utf-8")
    return path


def tree(folder):
    """{relative path: bytes} of every file under folder."""
    out = {}
    for base, _, files in os.walk(folder):
        for f in files:
            p = os.path.join(base, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, folder)] = fh.read()
    return out


def test_a_saved_look_is_copied_into_the_groups_folder_once_and_the_looks_folder_is_untouched(tmp_path):
    a_look(tmp_path, "My look")
    before = tree(tmp_path / "looks")
    assert looks.copy_into_groups(str(tmp_path)) == ["My look"]
    copied = tmp_path / "Groups" / "My look.json"
    assert json.loads(copied.read_text("utf-8")) == LOOKS["Rings"]
    assert tree(tmp_path / "looks") == before
    assert looks.copy_into_groups(str(tmp_path)) == []          # a second start copies nothing


def test_a_copied_look_deleted_from_the_library_is_not_copied_again(tmp_path):
    a_look(tmp_path, "My look")
    looks.copy_into_groups(str(tmp_path))
    os.remove(tmp_path / "Groups" / "My look.json")
    assert looks.copy_into_groups(str(tmp_path)) == []
    assert not (tmp_path / "Groups" / "My look.json").exists()


def test_a_look_named_as_a_group_already_in_the_library_is_copied_beside_it(tmp_path):
    a_look(tmp_path, "Layer FX")
    os.makedirs(tmp_path / "Groups")
    (tmp_path / "Groups" / "layer fx.json").write_text('{"mine": true}', "utf-8")
    assert looks.copy_into_groups(str(tmp_path)) == ["Layer FX (Look)"]
    assert json.loads((tmp_path / "Groups" / "layer fx.json").read_text("utf-8")) == {"mine": True}
    assert json.loads((tmp_path / "Groups" / "Layer FX (Look).json").read_text("utf-8")) == LOOKS["Rings"]


def test_every_look_is_copied_byte_for_byte_and_other_files_are_left(tmp_path):
    a_look(tmp_path, "One")
    a_look(tmp_path, "Two", LOOKS["Grid"])
    (tmp_path / "looks" / "notes.txt").write_text("not a Look", "utf-8")
    assert looks.copy_into_groups(str(tmp_path)) == ["One", "Two"]
    assert (tmp_path / "Groups" / "Two.json").read_bytes() == (tmp_path / "looks" / "Two.json").read_bytes()
    assert not (tmp_path / "Groups" / "notes.txt").exists()


def test_without_a_looks_folder_nothing_is_made(tmp_path):
    assert looks.copy_into_groups(str(tmp_path)) == []
    assert os.listdir(tmp_path) == []
    assert looks.copy_into_groups(None) == []                   # no settings folder


def test_looks_saved_after_the_copy_are_not_copied(tmp_path):
    a_look(tmp_path, "One")
    looks.copy_into_groups(str(tmp_path))
    a_look(tmp_path, "Later")                                   # an older build, run since
    assert looks.copy_into_groups(str(tmp_path)) == []


def test_the_looks_go_into_the_group_librarys_own_folder():
    assert looks.GROUPS == group_library.FOLDER


def test_a_copy_that_stopped_partway_finishes_without_copying_any_look_twice(tmp_path):
    a_look(tmp_path, "One")
    a_look(tmp_path, "Two", LOOKS["Grid"])
    os.makedirs(tmp_path / "Groups")
    (tmp_path / "Groups" / "One.json").write_bytes((tmp_path / "looks" / "One.json").read_bytes())   # no marker yet
    assert looks.copy_into_groups(str(tmp_path)) == ["Two"]
    assert sorted(os.listdir(tmp_path / "Groups")) == [".looks-copied", "One.json", "Two.json"]
