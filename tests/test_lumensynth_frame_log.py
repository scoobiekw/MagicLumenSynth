"""The frame log (frame_log.py): each late frame is written with what made it late, a bad minute doesn't flood
it, and the frames don't wait for it. The stalls here are made on purpose: a slow module, a collection, a
source that doesn't open, another thread holding the host's lock."""
import gc
import logging
import os
import re
import sys
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import frame_log  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth.background import Spell  # noqa: E402
from lumensynth.frame_log import SHOWING  # noqa: E402
from lumensynth.frame_log import FrameLog  # noqa: E402
from lumensynth.frame_log import FrameState  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
RIG = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "dial2", "module": "dial"},
                                  {"id": "camera1", "module": "camera_in"}]}
FPS, STALL = 10, 0.25       # a frame may take 100 ms, so a busy computer's own hiccups stay out of the log


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def no_camera(system, name, options, receives):
    time.sleep(STALL / 2)
    raise OSError(f"no camera {name}")


@pytest.fixture
def host(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path),
              receivers=no_camera) as h:
        h.load_patch(RIG)
        h.watching = set(h.graph.instances)
        yield h


def run(host, tmp_path, jobs, frames=12):
    """Run `frames` frames with jobs {frame: fn, run on the frame thread in that frame}; the log's lines."""
    path = tmp_path / "logs" / frame_log.NAME
    log = FrameLog(str(path), host)
    log.start("a test")
    try:
        live.run_live(host, (frames - 0.5) / FPS, fps=FPS, frame_log=log,
                      before_frame=lambda n: jobs.get(n, lambda: None)())
    finally:
        log.close()
    return path.read_text(encoding="utf-8").splitlines()


def line(lines, n):
    """The line of frame n."""
    found = [x for x in lines if f"frame {n}: " in x]
    assert len(found) == 1, "\n".join(lines)
    return found[0]


def cause(text):
    return re.search(r"cause: (.*?) \d", text)[1]


@pytest.fixture
def slow(monkeypatch):
    """{instance id: seconds its next pass takes}."""
    wait, run_one = {}, Graph._run

    def slowed(self, inst, t):
        time.sleep(wait.pop(inst.id, 0))
        return run_one(self, inst, t)
    monkeypatch.setattr(Graph, "_run", slowed)
    return wait


def test_a_slow_module_is_named(host, tmp_path, slow):
    lines = run(host, tmp_path, {6: lambda: slow.update(dial2=STALL)})
    text = line(lines, 6)
    assert cause(text) == f"{host.graph.instances['dial2'].name} (dial2)"
    assert f"slowest: {host.graph.instances['dial2'].name} (dial2) 2" in text
    assert re.search(r"of 100\.0 ms, CPU \d+\.\d \|", text)
    assert float(re.search(r"CPU (\d+\.\d)", text)[1]) < 100        # asleep, not at work
    assert "collection" not in text and "woke" not in text


def test_a_forced_collection_is_named_and_not_the_step_it_fell_in(host, tmp_path):
    slow = lambda phase, info: time.sleep(STALL if phase == "start" and info["generation"] == 2 else 0)   # noqa: E731

    def collect():
        gc.callbacks.append(slow)               # after the log's own: a collection of a great many objects
        gc.collect()
        gc.callbacks.remove(slow)
    text = line(run(host, tmp_path, {6: collect}), 6)
    assert cause(text) == "garbage collection"
    assert float(re.search(r"\| collection: full, ([\d.]+)", text)[1]) >= 1000 * STALL
    assert "collecting the Viewers' pictures" not in text


def test_a_missing_camera_that_holds_the_frame_up_is_named(host, tmp_path, slow):
    def look():
        host.apply_control_message("/lumensynth/camera1/device", ["A Camera That Is Gone"])
        slow.update(camera1=STALL)              # as a source that the frame waits for
    lines = run(host, tmp_path, {6: look})
    text = line(lines, 6)
    assert cause(text) == f"{host.graph.instances['camera1'].name} (camera1)"
    assert "opening: camera 'A Camera That Is Gone'" in text, "\n".join(lines)


def test_a_wait_for_the_hosts_lock_names_the_thread_that_had_it(host, tmp_path):
    def hold():
        with host.lock:
            held.set()
            time.sleep(STALL)
    held, n = threading.Event(), [0]

    def start():
        threading.Thread(target=hold, name="page request", daemon=True).start()
    present = host.present

    def then_hold():                            # as frame 5 ends its turn with the lock
        present()
        n[0] += 1
        if n[0] == 5:
            start()
            held.wait(5)
    host.present = then_hold
    text = line(run(host, tmp_path, {}), 6)
    assert cause(text) == "waiting for the host's lock"
    assert "held by page request" in text


def test_a_wait_for_the_lock_names_the_job_of_the_thread_that_had_it(host, tmp_path):
    def hold():
        with host.background.job("listing every value", most=0), host.lock:     # (most: it waits for no frame)
            held.set()
            time.sleep(STALL)
    held, n, present = threading.Event(), [0], host.present

    def then_hold():                            # as frame 5 ends its turn with the lock
        present()
        n[0] += 1
        if n[0] == 5:
            threading.Thread(target=hold, name="OSC feedback", daemon=True).start()
            held.wait(5)
    host.present = then_hold
    lines = run(host, tmp_path, {})
    text = line(lines, 6)
    assert cause(text) == "waiting for the host's lock"
    assert "held by OSC feedback: listing every value" in text
    assert "waiting for the host's lock: listing every value 1" in "\n".join(lines[-3:])


def test_what_a_frame_woke_made_and_logged_is_listed(host, tmp_path, slow):
    import logging  # noqa: PLC0415 (only here)

    def change():
        host.apply_edits([{"op": "add_instance", "instance": {"id": "card", "module": "testcard"}}])
        host.watching = set(host.graph.instances)
        logging.getLogger("lumensynth.media").warning("Media: opening a clip.mov")
        logging.getLogger("elsewhere").warning("not the app's")
        slow.update(card=STALL)
    text = line(run(host, tmp_path, {6: change}), 6)
    assert f"a new graph of {len(host.graph.instances)} instances" in text
    assert re.search(r"woke: [^|]*\(card\)", text) and re.search(r"made: \d+ picture", text)
    assert "1 program" in text or "programs" in text
    assert "log: Media: opening a clip.mov" in text and "elsewhere" not in text and "not the app's" not in text


def test_the_summary_counts_the_late_frames_and_their_causes(host, tmp_path, slow):
    jobs = {n: lambda: slow.update(dial2=STALL) for n in (4, 7)}
    lines = run(host, tmp_path, jobs)
    dial = f"{host.graph.instances['dial2'].name} (dial2)"
    assert lines[0].startswith("== ") and lines[0].endswith("a test")
    late = sum(" frame " in x for x in lines)
    at = next(i for i, x in enumerate(lines) if " late (" in x)
    assert re.search(rf"\d+ frames, {late} late \(", lines[at]) and "the longest 2" in lines[at]
    assert f"{dial} 2" in lines[at + 1] and lines[at + 1].strip().startswith("causes:")
    assert re.search(r"when: \d{4}-\d\d-\d\d \d\d:\d\d \d", lines[at + 2])


def test_a_run_with_no_late_frame_says_so(host, tmp_path):
    log = FrameLog(str(tmp_path / "x.log"), host)
    log.start()
    host.mark("a step")
    log.close()
    assert (tmp_path / "x.log").read_text(encoding="utf-8").rstrip().endswith("0 frames, none late")
    host.mark("not noted any more")
    assert log._marks == [("a step", log._marks[0][1])]


class Quiet:
    """A host with nothing in it."""
    mark = staticmethod(frame_log.no_mark)
    graph = None

    def __init__(self):
        self.state = FrameState({"a"}, 0, 0, (), (), {})

    def frame_state(self):
        return self.state


def steady(log, clock, steps, period=0.033):
    """One frame: steps [(name, seconds)], on `clock`, a list of one number."""
    log.ask(clock[0], None)
    log.begin()
    for name, seconds in steps:
        log.mark(name)
        clock[0] += seconds
    log.mark(SHOWING)
    log.end(period)


@pytest.fixture
def dry(tmp_path):
    """(log, clock, its file): a FrameLog on a clock the test moves."""
    clock = [1000.0]
    path = tmp_path / frame_log.NAME
    log = FrameLog(str(path), Quiet(), clock=lambda: clock[0], wall=lambda: 1_800_000_000 + clock[0])
    log.start("dry")
    yield log, clock, path
    log.close()


def test_the_cause_is_what_took_longer_than_usual_not_what_is_always_slow(dry):
    log, clock, path = dry
    for _ in range(4 * frame_log.SAMPLE):
        steady(log, clock, [("heavy", 0.025), ("light", 0.001)])
    steady(log, clock, [("heavy", 0.025), ("light", 0.015)])
    log.close()
    text = line(path.read_text(encoding="utf-8").splitlines(), 4 * frame_log.SAMPLE + 1)
    assert "40.0 of 33.0 ms" in text
    assert "cause: light 15.0 (usually 1.0) | slowest: heavy 25.0 (usually 25.0), light 15.0 (usually 1.0)" in text


PAGE = "building the page's state"


def started_late(log, clock, wait, work=0.010):
    """One frame that starts `wait` seconds after it could have, and runs for `work`."""
    ready = clock[0]
    clock[0] += wait
    log.ask(ready, None)
    log.begin()
    log.mark("heavy")
    clock[0] += work
    log.mark(SHOWING)
    log.end(0.033)


def working(log, *spells):
    """Give the log's host jobs that ran `spells`: (began, ended, name, CPU seconds or None)."""
    unit = log._cpu.per_second or 1
    rows = [Spell(a, b, name, "worker", None if cpu is None else cpu * unit) for a, b, name, cpu in spells]
    log.host.background = SimpleNamespace(spells=lambda: rows)


def last_late(log, path):
    log.close()
    return [x for x in path.read_text(encoding="utf-8").splitlines() if "cause:" in x][-1]


def test_a_frame_that_waits_to_start_names_the_job_that_had_the_interpreter(dry):
    log, clock, path = dry
    t = clock[0]
    working(log, (t - 0.005, t + 0.030, PAGE, 0.034), (t - 0.001, t + 0.002, "saving the last patch", 0.003))
    started_late(log, clock, 0.030)
    text = last_late(log, path)
    assert f"cause: waiting to start 30.0 (behind {PAGE})" in text and "threads at" not in text
    assert f"causes: waiting to start: {PAGE} 1" in path.read_text(encoding="utf-8")


def test_a_job_that_only_waited_is_not_blamed(dry):
    """It waited for the host's lock, which the frame had: it had next to no CPU time."""
    log, clock, path = dry
    t = clock[0]
    working(log, (t - 0.005, t + 0.050, PAGE, 0.0004))
    started_late(log, clock, 0.030, work=0.020)
    text = last_late(log, path)
    assert PAGE not in text and "cause: waiting to start 30.0 |" in text


def test_the_jobs_at_work_beside_a_late_frame_are_listed(dry):
    log, clock, path = dry
    t = clock[0]
    working(log, (t + 0.001, t + 0.021, PAGE, 0.015), (t + 0.030, t + 0.0305, "saving the last patch", 0.0005),
            (t - 1.0, t - 0.9, "making the controllers' layout", 0.1))
    started_late(log, clock, 0.0, work=0.040)
    text = last_late(log, path)
    assert f"| meanwhile: {PAGE} 15.0" in text and "saving" not in text and "layout" not in text


def test_with_no_job_known_it_says_where_the_threads_were_that_are_not_usually_there(dry, monkeypatch):
    log, clock, path = dry
    resting, busy = ("OSC", ("C:/app/lumensynth/osc.py", 20, "serve")), ("poll", ("C:/app/lumensynth/page_state.py", 88, "memo"))
    now = [(resting,)]
    monkeypatch.setattr(frame_log, "places", lambda: now[0])
    for _ in range((frame_log.LEARNED + 1) * frame_log.SAMPLE):
        steady(log, clock, [("heavy", 0.010)])
    now[0] = (resting, busy)
    started_late(log, clock, 0.030)
    assert "threads at: page_state.py:88 memo (poll)" in last_late(log, path)


def test_places_gives_each_other_threads_innermost_call_in_the_app(tmp_path):
    go = threading.Event()
    t = threading.Thread(target=go.wait, args=(10,), name="resting", daemon=True)
    log = FrameLog(str(tmp_path / "x.log"), Quiet())
    log.start()                                     # its writer waits for a frame, in a queue's own code
    t.start()
    try:
        deadline = time.monotonic() + 5
        while (found := dict(frame_log.places())).get("frame-log", ("", 0, ""))[2] != "_write" and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        go.set()
        log.close()
    assert found["frame-log"][0].endswith("frame_log.py") and found["frame-log"][2] == "_write"
    assert found["resting"][0].endswith("threading.py") and threading.current_thread().name not in found


def test_a_wait_for_the_projectors_screens_is_late_only_past_half_a_frame_more(dry):
    log, clock, path = dry
    for wait in (0.030, 0.045):
        log.ask(clock[0], None)
        log.begin()
        log.mark(SHOWING)
        clock[0] += wait
        log.end(0.033)
    for wait in (0.030, 0.055):
        log.ask(clock[0], None)
        log.begin()
        log.mark(SHOWING)
        clock[0] += wait
        log.end(0.033)
    log.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert sum(" frame " in x for x in lines) == 1 and "cause: showing it on the projectors 55.0" in line(lines, 4)


def test_a_bad_minute_is_a_few_lines_and_pushes_nothing_out(dry, tmp_path):
    log, clock, path = dry
    clock[0] = 1_000_020.0                                  # 1_801_000_020 s: a minute's start
    steady(log, clock, [("the first", 0.050)])
    for n in range(1400):                                   # 50 s of nothing but late frames
        steady(log, clock, [("the worst" if n == 700 else f"step {n % 3}", 0.200 if n == 700 else 0.035)])
        while log._queue.qsize() > frame_log.BACKLOG // 2:
            time.sleep(0.001)
    clock[0] += 60
    for _ in range(2 * frame_log.SAMPLE):                   # good frames end the bad minute
        steady(log, clock, [("step 1", 0.001)])
    until = time.monotonic() + 5
    while "more late frames" not in path.read_text(encoding="utf-8") and time.monotonic() < until:
        time.sleep(0.01)
    assert "more late frames" in path.read_text(encoding="utf-8")
    steady(log, clock, [("the last", 0.050)])
    log.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 + frame_log.LINES + 2 + 1 + 3
    assert "cause: the first" in lines[1] and "cause: the last" in lines[-4]
    more = next(x for x in lines if "more late frames this minute" in x)
    assert f"and {1401 - frame_log.LINES} more" in more and "step 1 4" in more and "the worst 1" in more
    assert "cause: the worst 200.0" in lines[lines.index(more) + 1]
    assert f"{1402 + 2 * frame_log.SAMPLE:,} frames, 1,402 late (" in lines[-3]


def test_the_frames_never_wait_for_the_file(dry, monkeypatch):
    log, clock, path = dry
    hold, threads = threading.Event(), set()
    emit = frame_log.SharedRotatingFileHandler.emit

    def slow_disk(self, record):
        threads.add(threading.current_thread().name)
        hold.wait(10)
        emit(self, record)
    monkeypatch.setattr(frame_log.SharedRotatingFileHandler, "emit", slow_disk)
    began = time.perf_counter()
    for _ in range(frame_log.BACKLOG + 200):
        steady(log, clock, [("slow", 0.050)])
    assert time.perf_counter() - began < 5                  # (the disk is still at the first line)
    hold.set()
    log.close()
    assert threads == {"frame-log"}
    text = path.read_text(encoding="utf-8")
    assert f"{frame_log.BACKLOG + 200} late" in text and re.search(r"   \d+ of them came faster", text)


def test_a_log_that_cannot_be_written_costs_only_itself(tmp_path, caplog):
    (tmp_path / "file").write_text("")
    log = FrameLog(str(tmp_path / "file" / "x.log"), Quiet())
    log.start()
    steady(log, [0.0], [("slow", 0.0)])
    log.close()
    assert "no log of late frames" in caplog.text


@pytest.mark.parametrize("where", ["start", "_ask", "begin", "mark", "_end"])
def test_what_fails_in_the_log_stops_the_log_and_never_the_frames(host, tmp_path, caplog, monkeypatch, where):
    """Every part of it that the frame thread runs, broken in the third frame (start: before the first)."""
    path, ran = tmp_path / frame_log.NAME, []

    def clock():
        if sys._getframe(1).f_code.co_name == where and len(ran) >= 3:
            raise RuntimeError("broken on purpose")
        return time.perf_counter()
    if where == "start":
        monkeypatch.setattr(host, "frame_state", lambda: 1 / 0)
    log = FrameLog(str(path), host, clock=clock)
    log.start()
    frames, _ = live.run_live(host, 0.5, fps=30, frame_log=log, each_frame=ran.append)
    assert frames == len(ran) >= 6
    assert log.failed and caplog.text.count("the log of late frames stopped") == 1
    assert host.mark is frame_log.no_mark
    assert not any(isinstance(h, frame_log.Notes) for h in logging.getLogger().handlers)
    log.close()
    if where != "start":                                    # (which had no file yet)
        assert "the log stopped in it" in path.read_text(encoding="utf-8")


def test_a_log_line_whose_words_dont_fit_harms_no_one_who_logs_it(monkeypatch):
    monkeypatch.setattr(logging, "raiseExceptions", False)  # (as handleError's print to stderr)
    notes = frame_log.Notes()
    notes.handle(logging.LogRecord("lumensynth.x", logging.INFO, "", 0, "%d pictures", ("no",), None))
    assert not notes.rows


@pytest.mark.timing
def test_a_normal_frame_costs_under_a_tenth_of_a_millisecond(tmp_path):
    log = FrameLog(str(tmp_path / "x.log"), Quiet())
    log.start()
    ids, took = [f"instance{n}" for n in range(135)], []    # as the 119-instance show patch marks
    lock = threading.RLock()
    for _ in range(3000):
        t = time.perf_counter()
        log.ask(t, lock)
        log.begin()
        for i in ids:
            log.mark(i)
        log.mark(SHOWING)
        log.end(1.0)
        took.append(time.perf_counter() - t)
    log.close()
    assert sorted(took)[len(took) // 2] < 0.0001
