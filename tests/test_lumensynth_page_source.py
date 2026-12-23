"""The pages' script files (lumensynth/page/, lumensynth/controller_page/) are served joined
(page_source.py, #725, #688)."""
import os
import re
import shutil
import subprocess

import pytest

from lumensynth import page_source

NODE = shutil.which("node")


def test_every_script_file_is_named_once_in_page_html():
    named = page_source.scripts()
    on_disk = sorted("page/" + n for n in os.listdir(page_source.SCRIPT_DIR) if n.endswith(".js"))
    assert sorted(named) == on_disk                 # none left out, none missing
    assert len(set(named)) == len(named)


def test_the_page_is_served_as_one_script_in_the_files_order():
    text = page_source.page_text()
    assert "<script src=" not in text
    assert len(re.findall(r"<script\b", text)) == 1      # one scope: boot() starts before the panes are declared
    body = text[text.index("<script>\n") + len("<script>\n"):text.index("</script>")]
    files = []
    for name in page_source.scripts():
        with open(os.path.join(page_source.HERE, name), encoding="utf-8") as f:
            files.append(f.read())
    assert body == "".join(files)
    assert all(f.endswith("\n") for f in files)          # so one file's last line never runs into the next's
    assert body.startswith('"use strict";\n')


def test_every_script_file_of_the_controller_page_is_named_once_in_its_html():
    named = page_source.controller_scripts()
    on_disk = sorted("controller_page/" + n for n in os.listdir(page_source.CONTROLLER_DIR) if n.endswith(".js"))
    assert sorted(named) == on_disk and len(set(named)) == len(named)


def test_the_controller_page_is_served_as_two_scripts_each_in_a_block_of_its_own():
    """The controller and the Viewer pop-out both name a `$` and a `CODE`: each is one strict
    script inside a block, as the page had them before its scripts were files."""
    text = page_source.controller_text()
    assert "<script src=" not in text
    bodies = re.findall(r"<script>\n(.*?)</script>\n", text, re.S)
    assert len(bodies) == 2 and len(re.findall(r"<script\b", text)) == 2
    assert all(b.startswith('"use strict";\n{\n') and b.endswith("}\n") for b in bodies)
    files = {name: open(os.path.join(page_source.HERE, name), encoding="utf-8").read() for name in page_source.controller_scripts()}
    assert all(f.endswith("\n") for f in files.values())
    names = list(files)
    assert bodies[0] == '"use strict";\n{\n' + "".join(files[n] for n in names[:-1]) + "}\n"
    assert names[-1] == "controller_page/viewers.js" and files[names[-1]] in bodies[1]


@pytest.mark.skipif(NODE is None, reason="node parses the scripts")
@pytest.mark.parametrize("served", [page_source.page_text, page_source.controller_text])
def test_each_joined_script_parses(served, tmp_path):
    # one scope: a name declared in two of its files keeps the whole script from running, and the page stays empty
    for k, script in enumerate(re.findall(r"<script>\n(.*?)</script>", served(), re.S)):
        path = tmp_path / f"script{k}.js"
        path.write_text(script, encoding="utf-8")
        ran = subprocess.run([NODE, "--check", str(path)], capture_output=True, encoding="utf-8")
        assert ran.returncode == 0, ran.stderr
