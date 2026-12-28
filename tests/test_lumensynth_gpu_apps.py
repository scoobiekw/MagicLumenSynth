"""The note about programs holding a lot of graphics memory as the app starts (gpu_apps.py)."""
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from lumensynth import gpu_apps  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

MB = 1 << 20
CARD, OTHER = "luid_0x00000000_0x00012FBA_", "luid_0x00000000_0x000163d6_"
PROGRAMS = {10: "MagicLumenSynth", 11: "dwm", 12: "chrome", 13: "chrome", 14: "ArmouryCrate", 15: "obs64", 16: "msedgewebview2",
            17: "MagicLumenSynth"}


def readings(**held):
    return [(f"pid_{pid[1:]}_{CARD.lower()}phys_0", mb * MB) for pid, mb in held.items()]


def heavy(found):
    return [(name, size // MB) for name, size in gpu_apps.heavy(found, CARD, PROGRAMS.get, own=10)]


def test_a_program_counts_with_all_its_processes_and_windows_own_and_ours_dont():
    # as measured on the show laptop
    assert heavy(readings(p10=4832, p11=755, p12=150, p13=260, p14=147, p16=300, p99=500)) == [("Google Chrome", 410)]
    assert heavy(readings(p12=210, p15=900, p17=2000)) == [("Another copy of MagicLumenSynth", 2000), ("OBS", 900), ("Google Chrome", 210)]
    assert heavy([(f"pid_12_{OTHER}phys_0", 900 * MB), ("_total", 900 * MB)]) == []         # another card's


def test_the_note_names_them():
    assert gpu_apps.note([]) == ""
    assert gpu_apps.note([("Google Chrome", 410 * MB)]).startswith("Google Chrome is using 410 MB of graphics memory. Close it")
    both = gpu_apps.note([("OBS", 900 * MB), ("Google Chrome", 410 * MB)])
    assert "OBS (900 MB), Google Chrome (410 MB)" in both


def test_the_note_goes_once_the_program_is_closed_and_nothing_looks_again():
    seen, left = [], [[("OBS", 900 * MB)], [("OBS", 900 * MB)], []]
    apps = gpu_apps.GpuApps(lambda: CARD, look=lambda card: seen.append(apps.text) or left.pop(0), after=0, every=0)
    apps.run(threading.Event())
    assert seen[0] == "" and "OBS" in seen[2] and apps.text == "" and left == []


def test_dismissed_it_stays_away():
    apps = gpu_apps.GpuApps(lambda: CARD, look=lambda card: apps.dismiss() or [("OBS", 900 * MB)], after=0, every=0)
    apps.run(threading.Event())
    assert apps.text == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own counters")
def test_a_process_is_named_by_its_exe():
    assert gpu_apps.program(os.getpid()).lower().startswith("python")
    assert gpu_apps.program(0) is None
    assert isinstance(gpu_apps.look(CARD), list)


@pytest.mark.skipif(sys.platform != "win32", reason="the note is Windows' alone, and on software GL the page doesn't reliably load in time (#918)")
@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_the_window_shows_the_note_until_got_it(folder):  # noqa: F811
    note = "document.querySelector('#gpuApps')"
    with running(folder) as app, page_probe.Browser(app.url, gpu=False) as page:
        def until(js, seconds=20):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if page.evaluate(js):
                    return
                time.sleep(0.1)
            raise AssertionError(f"never: {js}; the note is {page.evaluate(f'{note} && {note}.outerHTML')}")
        page_probe.settle(page, 1)
        app.gpu_apps.text = gpu_apps.note([("Google Chrome", 410 * MB)])
        until(f"{note} && {note}.textContent.includes('Google Chrome is using 410 MB')")
        page.evaluate(f"{note}.querySelector('button').click()")
        until(f"{note}.textContent === ''")
        assert app.gpu_apps.text == ""
