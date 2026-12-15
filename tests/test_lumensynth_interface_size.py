"""View > Interface size (scoobiekw/MagicLumenSynth#406): the page's text and controls at 100, 125
or 150 %, kept in the settings folder (interface.json) and followed by every window's page: the
main window's and the pane windows' (state's "interface"). The page applies it as CSS zoom on its
root (page.html interfaceSize)."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import menu  # noqa: E402
from lumensynth import settings  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402

PAGE = os.path.join(ROOT, "lumensynth", "page.html")


def test_the_size_is_kept_in_the_settings_folder(tmp_path):
    folder = str(tmp_path)
    assert settings.read_interface(folder) == settings.DEFAULT_INTERFACE == {"size": 100}
    assert settings.INTERFACE_SIZES == (100, 125, 150)
    assert settings.write_interface(folder, {"size": 150}) == {"size": 150}
    with open(os.path.join(folder, settings.INTERFACE), encoding="utf-8") as f:
        assert json.load(f) == {"size": 150}
    assert settings.read_interface(folder) == {"size": 150}
    assert settings.check_interface({"size": "125 %"}) == {"size": 125}
    assert settings.check_interface({}) == {"size": 100}


@pytest.mark.parametrize("bad", [{"size": 110}, {"size": True}, {"size": "big"}, {"size": None},
                                 {"scale": 125}, [125]])
def test_a_size_that_wont_do_is_refused_and_never_kept(tmp_path, bad):
    with pytest.raises(ValueError):
        settings.check_interface(bad)
    with pytest.raises(ValueError):
        settings.write_interface(str(tmp_path), bad)
    assert not os.path.exists(os.path.join(tmp_path, settings.INTERFACE))


def test_a_damaged_file_reads_as_the_default(tmp_path):
    with open(os.path.join(tmp_path, settings.INTERFACE), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert settings.read_interface(str(tmp_path)) == {"size": 100}
    with open(os.path.join(tmp_path, settings.INTERFACE), "w", encoding="utf-8") as f:
        json.dump({"size": 175}, f)
    assert settings.read_interface(str(tmp_path)) == {"size": 100}


@pytest.mark.parametrize("window", ["main", "window2"])
def test_view_offers_each_size_with_the_one_in_use_checked_in_every_window(window):
    sizes = item(menu_of(menu.build(window, {**CTX, "interface_size": 125}), "View"), "Interface size")
    assert [(i["label"], i["action"], i["args"], i["checked"]) for i in sizes["items"]] == [
        ("100 %", "interface_size", {"size": 100}, False),
        ("125 %", "interface_size", {"size": 125}, True),
        ("150 %", "interface_size", {"size": 150}, False)]
    assert "interface_size" in menu.ACTIONS


def test_without_a_size_the_menu_checks_100():
    sizes = item(menu_of(menu.build("main", CTX), "View"), "Interface size")["items"]
    assert [i["checked"] for i in sizes] == [True, False, False]


def test_the_page_applies_it_as_zoom_from_config_and_every_state_and_its_menu_action_keeps_it():
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    assert "interfaceSize(CFG.interface)" in page and "interfaceSize(s.interface)" in page
    assert 'document.documentElement.style.zoom' in page
    assert re.search(r'interface_size: async a => \{\s*const r = await done\(await api\("/api/settings", '
                     r'\{interface: \{size: a\.size\}\}\)\)', page)


def test_the_app_keeps_it_serves_it_and_reads_it_again_at_the_next_start(tmp_path):
    """--no-gl: no Host (needs no GL), as the setting doesn't."""
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.json("/api/config")["interface"] == {"size": 100}
        assert a.json("/api/state")["interface"] == {"size": 100}
        got = a.json("/api/settings")
        assert got["interface"] == {"size": 100} and got["interface_sizes"] == [100, 125, 150]
        assert a.post("/api/settings", {"interface": {"size": 150}}) == {"ok": True, "interface": {"size": 150}}
        refused = a.post("/api/settings", {"interface": {"size": 200}})
        assert refused["ok"] is False and "100 %, 125 %, 150 %" in refused["error"]
        assert a.json("/api/state")["interface"] == {"size": 150}      # every window's page follows it
        for window in ("main", "window2"):
            view = next(m["items"] for m in a.json(f"/api/menu?window={window}")["menus"] if m["id"] == "view")
            sizes = next(i for i in view if i.get("label") == "Interface size")["items"]
            assert [i["checked"] for i in sizes] == [False, False, True]
    finally:
        a.close()
    assert settings.read_interface(str(tmp_path)) == {"size": 150}
    b = App(tmp_path, None, "--no-gl")
    try:
        assert b.json("/api/config")["interface"] == {"size": 150}
    finally:
        b.close()
