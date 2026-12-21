"""The page's script files (lumensynth/page/) are served as one script (page_source.py, #725)."""
import os
import re

from lumensynth import page_source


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
