"""The log file (lumensynth/logfile.py, #347): what the app logs lands in logs/lumensynth.log in
the settings folder as well as on stderr, rotating at MAX_BYTES. The app started in a temp
settings folder writes its own log there (test_lumensynth_app.py)."""
import logging
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import logfile  # noqa: E402
from lumensynth import menu  # noqa: E402


@pytest.fixture
def root_logging():
    """Put the root logger and the exception hooks back as they were after the test."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    hooks = sys.excepthook, threading.excepthook
    yield
    for h in root.handlers:
        if h not in handlers:
            h.close()
    root.handlers[:] = handlers
    root.setLevel(level)
    sys.excepthook, threading.excepthook = hooks


def read(path):
    for h in logging.getLogger().handlers:
        h.flush()
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_a_log_line_lands_in_the_settings_folders_log_file(tmp_path, root_logging):
    path = logfile.setup(tmp_path)
    assert path == os.path.join(str(tmp_path), "logs", "lumensynth.log")
    assert logfile.folder(tmp_path) == os.path.dirname(path)
    logging.getLogger("lumensynth.projectors").warning("projector window on screen 3 went missing")
    text = read(path)
    assert "WARNING" in text and "lumensynth.projectors: projector window on screen 3 went missing" in text


def test_setting_up_twice_logs_each_line_once(tmp_path, root_logging):
    logfile.setup(tmp_path)
    path = logfile.setup(tmp_path)
    logging.getLogger("x").info("once")
    assert read(path).count("once") == 1


def test_an_uncaught_exception_in_a_thread_is_logged(tmp_path, root_logging):
    threading.excepthook = lambda args: None        # what logfile's hook calls after it: not pytest's warning
    path = logfile.setup(tmp_path)

    def boom():
        raise RuntimeError("the PTZ thread fell over")
    t = threading.Thread(target=boom, name="ptz")
    t.start()
    t.join()
    text = read(path)
    assert "uncaught exception in thread ptz" in text and "RuntimeError: the PTZ thread fell over" in text


def test_it_rotates_and_keeps_a_few(tmp_path, root_logging, monkeypatch):
    monkeypatch.setattr(logfile, "MAX_BYTES", 2000)
    path = logfile.setup(tmp_path)
    for n in range(200):
        logging.getLogger("x").info("line %d %s", n, "." * 50)
    read(path)
    names = sorted(os.listdir(os.path.dirname(path)))
    assert names == ["lumensynth.log"] + [f"lumensynth.log.{n}" for n in range(1, logfile.BACKUPS + 1)]
    assert os.path.getsize(path) <= 2000


def test_no_stderr_logs_to_the_file_alone(tmp_path, root_logging, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)            # the --windowed exe
    path = logfile.setup(tmp_path)
    logging.getLogger("x").error("still kept")
    assert "still kept" in read(path)


def test_help_shows_the_log_folder():
    help_items = next(m["items"] for m in menu.build("main", {})["menus"] if m["id"] == "help")
    assert any(i.get("action") == "log_folder" for i in help_items)
    assert "log_folder" in menu.ACTIONS


def test_another_copy_holding_the_file_open_stops_rotation_not_logging(tmp_path, root_logging, monkeypatch):
    """Two copies sharing a settings folder: while one can't rename the file (the other has it
    open, on Windows) it keeps every line and leaves the older files where they are."""
    monkeypatch.setattr(logfile, "MAX_BYTES", 2000)
    path = logfile.setup(tmp_path)
    with open(path + ".1", "w", encoding="utf-8") as f:
        f.write("older\n")

    def held(src, dst):
        raise PermissionError(32, "being used by another process", src)
    monkeypatch.setattr(os, "replace", held)
    for n in range(100):
        logging.getLogger("x").info("line %d %s", n, "." * 50)
    text = read(path)
    assert all(f"line {n} " in text for n in range(100))
    assert sorted(os.listdir(os.path.dirname(path))) == ["lumensynth.log", "lumensynth.log.1"]
    with open(path + ".1", encoding="utf-8") as f:
        assert f.read() == "older\n"
    assert f" {os.getpid()} INFO " in text           # whose line it is


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere a file another process has open still renames")
def test_on_windows_a_second_handle_on_the_file_is_survived(tmp_path, root_logging, monkeypatch):
    monkeypatch.setattr(logfile, "MAX_BYTES", 2000)
    path = logfile.setup(tmp_path)
    other = logfile.SharedRotatingFileHandler(path, maxBytes=10 ** 9, encoding="utf-8")    # the other copy
    try:
        for n in range(100):
            logging.getLogger("x").info("line %d %s", n, "." * 50)
        assert "line 99 " in read(path)
    finally:
        other.close()
