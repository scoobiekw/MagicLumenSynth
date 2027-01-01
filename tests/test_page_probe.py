"""The browser the page tests drive (tools/page_probe.py) gets its page, or says what it shows instead (#918, #923)."""
import contextlib
import os
import socket
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402

pytestmark = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
PAGE = b"<!DOCTYPE html><title>here</title><p>the page"


@contextlib.contextmanager
def serving(unanswered):
    """A page whose first `unanswered` requests never get an answer: its address, and the requests it got."""
    asked, held = [], []

    def answer(s):
        try:
            line = s.recv(65536).split(b"\r\n")[0].decode()
            if line.startswith("GET /page"):            # not the browser's own, for an icon
                asked.append(line)
                if len(asked) > unanswered:
                    s.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n" % len(PAGE) + PAGE)
        except OSError:                                 # the browser went
            pass

    def serve():
        while True:
            try:
                s, _ = server.accept()
            except OSError:
                return
            held.append(s)
            threading.Thread(target=answer, args=(s,), daemon=True).start()     # a browser may open one it says nothing on
    server = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=serve, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.getsockname()[1]}/page?k=1", asked
    finally:
        server.close()
        for s in held:
            s.close()


def test_a_browser_that_never_gets_its_page_is_replaced(monkeypatch):
    monkeypatch.setattr(page_probe, "LOAD_WAIT", 5.0)
    with serving(unanswered=1) as (url, asked):
        with pytest.warns(UserWarning, match=r"still shows about:blank \(complete\), not .*: starting another"):
            with page_probe.Browser(url, gpu=False) as page:
                assert page.evaluate("document.body.textContent").strip() == "the page"
                assert page.where().startswith(url) and len(asked) == 2


def test_a_browser_that_never_lists_its_page_is_replaced(monkeypatch):
    """The other way it went wrong on CI's Linux: nothing at the page's address, listed or loading."""
    monkeypatch.setattr(page_probe, "LOAD_WAIT", 3.0)
    started, popen = [], page_probe.subprocess.Popen

    def start(args, **more):
        started.append(args)
        return popen(args if len(started) > 1 else [*args[:-1], "about:blank"], **more)
    monkeypatch.setattr(page_probe.subprocess, "Popen", start)
    with serving(unanswered=0) as (url, asked):
        with pytest.warns(UserWarning, match=r"still shows only .*about:blank.*, not .*: starting another"):
            with page_probe.Browser(url, gpu=False) as page:
                assert page.evaluate("document.body.textContent").strip() == "the page"
                assert len(started) == 2 and len(asked) == 1


def test_a_page_that_comes_is_asked_for_once(recwarn):
    with serving(unanswered=0) as (url, asked), page_probe.Browser(url, gpu=False) as page:
        assert page.evaluate("document.body.textContent").strip() == "the page"
        assert len(asked) == 1 and not recwarn.list


def test_a_browser_that_never_shows_its_page_says_what_it_shows(monkeypatch):
    monkeypatch.setattr(page_probe, "LOAD_WAIT", 1.0)
    said = r"never loaded .*/page\?k=1: it shows about:blank \(complete\), as the one before it showed about:blank"
    with serving(unanswered=99) as (url, _), pytest.warns(UserWarning):
        with pytest.raises(page_probe.ProbeError, match=said):
            page_probe.Browser(url, gpu=False).__enter__()
