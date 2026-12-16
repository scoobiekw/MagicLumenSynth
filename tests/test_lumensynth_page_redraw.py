"""The page's redraw on a big patch (scoobiekw/MagicLumenSynth#579): the Performance instrument (about
100 instances, 1,500 parameters, 13,000 MIDI learn buttons) made every poll rewrite the page, a second
a poll, and froze the node graph's zoom; no test saw it. This one opens that patch in the page, in a
headless Edge or Chrome, and counts what a redraw of an unchanged state writes, how big the page
is and whether render reads layout (#580): counts, not times, so it fails only when the page does
more. tools/page_profile.py measures the same way (tools/page_probe.py), with the times. Skips
without Edge or Chrome."""
import os
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth.app import App  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "performance_instrument.json")

# A redraw of an unchanged state writes about 55 times since #580's first part (the tally, trigger
# and bus buttons, groups and rows shown, readouts skip unchanged writes too: the rest is the clock,
# the frame rate and the like, which do change); about 1,100 after #579 (the rows, labels and MIDI
# buttons); before it, every button, row and label: tens of thousands.
MAX_WRITES = 150
# About 234,000 elements today. #580 (the further page work) should bring this down: lower it then.
MAX_ELEMENTS = 250_000

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# On the Linux CI job's software GL (Mesa llvmpipe, serial, 4 cores) the 104-instance patch reached the
# page in one run and not within the settle time in the next: the counts are checked on Windows, which
# has a GPU, and are the same on any platform, since they count the page's writes, not its time.
on_windows = pytest.mark.skipif(sys.platform != "win32",
                                reason="the page redraw counts are checked on Windows: on software GL the "
                                       "104-instance patch doesn't reliably reach the page in time")


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# The patch's 104 instances share the runner's GPU with the other tests' workers: few frames, and a
# browser without the GPU, since the counts need neither.
@pytest.fixture(scope="module")
def app(tmp_path_factory):
    check_context(330)
    folder = str(tmp_path_factory.mktemp("settings"))
    before = os.environ.get("LUMENSYNTH_CONFIG_DIR")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
    a = App(folder, (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=5, advertise=False)
    a.start()
    try:
        opened = a.open_patch_file(PATCH)
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


@needs_browser
@on_windows
def test_an_unchanged_redraw_of_the_performance_instrument_writes_almost_nothing(app):
    instances = len(app.state()["instances"])
    assert instances > 90, "the Performance instrument is the big patch this checks"
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, instances)
        got = page_probe.redraw(page)
        reads = page_probe.layout_reads(page)

    assert got["writes"] < MAX_WRITES, f"a redraw of an unchanged state wrote {got['writes']} times"
    assert got["elements"] < MAX_ELEMENTS, f"the page has {got['elements']} elements"
    # A layout read inside render, after its writes, restyled the whole page there and then, ~12 ms
    # a poll (#580): a panel asks whether it's on screen in afterLayout, after render.
    assert reads["reads"] == 0, f"render read layout {reads['reads']} times: {reads['where'][:5]}"


COMMENTS = ("(() => { const w = document.createTreeWalker(document, NodeFilter.SHOW_COMMENT); let n = 0;"
            " while (w.nextNode()) if (w.currentNode.data === 'MIDI learn') n++; return n; })()")


def reload_hidden(page, instances):
    """Hide MIDI learn (View > MIDI Learn buttons, kept in the page's localStorage) and load the
    page again, as it starts after a performer hid it."""
    page.evaluate("localStorage.setItem(MIDI_LEARN_KEY, 'off'); setTimeout(() => location.reload(), 50); 1")
    time.sleep(1.0)
    end = time.monotonic() + 60
    while True:                          # the page reloading: no context to evaluate in for a moment
        try:
            if page.evaluate("typeof midiLearnShown === 'function' && !midiLearnShown()"):
                break
        except page_probe.ProbeError:
            pass
        assert time.monotonic() < end, "the page didn't load again"
        time.sleep(0.25)
    return page_probe.settle(page, instances)


@needs_browser
@on_windows
def test_with_midi_learn_hidden_the_page_builds_no_learn_buttons_until_it_shows(app):
    # #580: the Performance instrument's page had about 13,000 learn buttons (3 elements each)
    # built and hidden by CSS; hidden, it builds none, and showing learn builds them in place.
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, gpu=False) as page:
        shown_elements = page_probe.settle(page, instances)
        shown = page.evaluate("document.querySelectorAll('span.midi').length")
        hidden_elements = reload_hidden(page, instances)
        assert page.evaluate("document.querySelectorAll('span.midi, span.midi button').length") == 0
        slots = page.evaluate(COMMENTS)
        page.evaluate("showMidiLearn(true); 1")
        built = page.evaluate("document.querySelectorAll('span.midi').length")
        left = page.evaluate(COMMENTS)
    assert shown > 10_000, f"the patch had {shown} learn buttons: is it still the big one?"
    assert slots >= shown and built >= shown and left == 0, (shown, slots, built, left)
    assert shown_elements - hidden_elements > 2 * shown, (shown_elements, hidden_elements)


def test_page_profile_help_runs():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "page_profile.py"), "--help"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "--patch" in p.stdout and "own_copy.ps1" in p.stdout
