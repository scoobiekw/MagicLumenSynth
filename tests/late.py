"""The page's tests as on a busy computer: LUMENSYNTH_LATE=1 python -m pytest -n 4 -m "not timing"

Every poll reaches the page POLL seconds after the app read it, and a page's edit or control message
reaches the app EDIT seconds after it was sent, in an app a test starts as a process of its own too (ARGV). A test that looks before the page or the app has caught up fails here each
time, rather than now and then in CI, and so does a page that believes a poll older than its own last
change. conftest.py then runs the page's tests alone; CI does so when the page or its tests change
(Test the page late, .github/workflows/tests.yml)."""
import functools
import os
import re
import runpy
import sys
import threading
import time

import pytest

from lumensynth.app import App

POLL, EDIT = 0.35, 0.25
ARGV = ([sys.executable, "-c", "import sys; sys.path.insert(0, 'tests'); import late; late.run()"]     # from the repo's root
        if os.environ.get("LUMENSYNTH_LATE") else [sys.executable, "-m", "lumensynth"])
OPENS = r"page_probe\.Browser\(\w+\.url"        # the app's own page: the web controller's asks nothing of these delays


@functools.cache
def is_page_test(path):
    """Whether the test file `path` opens the app's page in a browser."""
    return bool(re.search(OPENS, path.read_text(encoding="utf-8")))


def _after(call):
    @functools.wraps(call)
    def later(self, *args, **more):
        if threading.current_thread() is not threading.main_thread():       # the page's: a test's own is at once
            time.sleep(EDIT)
        return call(self, *args, **more)
    return later


def slow(put):
    """Put the delays in, each by put(App, name, the slowed method)."""
    poll_state = App.poll_state

    def late_poll(self, since=None):
        got = poll_state(self, since)
        time.sleep(POLL)
        return got
    put(App, "poll_state", late_poll)
    for name in ("edit", "control"):
        put(App, name, _after(getattr(App, name)))


def run():
    """python -m lumensynth, late."""
    slow(setattr)
    runpy.run_module("lumensynth", run_name="__main__", alter_sys=True)


@pytest.fixture(autouse=True)
def late(monkeypatch):
    slow(monkeypatch.setattr)
