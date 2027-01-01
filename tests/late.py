"""The page's tests as on a busy computer: LUMENSYNTH_LATE=1 python -m pytest -n 4 -m "not timing"

Every poll reaches the page POLL seconds after the app read it, and a page's edit reaches the app EDIT
seconds after it was sent. A test that looks before the page or the app has caught up fails here each
time, rather than now and then in CI, and so does a page that believes a poll older than its own last
change. conftest.py then runs the page's tests alone; CI does so when the page or its tests change
(Test the page late, .github/workflows/tests.yml)."""
import functools
import re
import threading
import time

import pytest

from lumensynth.app import App

POLL, EDIT = 0.35, 0.25
OPENS = r"page_probe\.Browser\(\w+\.url"        # the app's own page: the web controller's asks nothing of these delays


@functools.cache
def is_page_test(path):
    """Whether the test file `path` opens the app's page in a browser."""
    return bool(re.search(OPENS, path.read_text(encoding="utf-8")))


@pytest.fixture(autouse=True)
def late(monkeypatch):
    poll_state, edit = App.poll_state, App.edit

    def late_poll(self, since=None):
        got = poll_state(self, since)
        time.sleep(POLL)
        return got

    def late_edit(self, edits, outputs=False):
        if threading.current_thread() is not threading.main_thread():       # the page's: a test's own is at once
            time.sleep(EDIT)
        return edit(self, edits, outputs)
    monkeypatch.setattr(App, "poll_state", late_poll)
    monkeypatch.setattr(App, "edit", late_edit)
