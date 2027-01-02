"""Starting a thread from the frame thread without waiting for it.

Thread.start() returns once the new thread runs. With every core busy that is when Windows next gives it a turn, up
to 15.6 ms later: nearly all of a frame at 60 fps. start_soon() hands the thread to one that already runs, which
starts it and does the waiting. Until then it has no ident, is_alive() is False and join() raises.
"""
import logging
import queue
import threading

log = logging.getLogger("lumensynth.thread_start")

_waiting = queue.SimpleQueue()
_lock = threading.Lock()
_starter = None


def _run():
    while True:
        thread = _waiting.get()
        try:
            thread.start()
        except RuntimeError as e:       # no more threads to be had: the next may start
            log.error("the thread %r didn't start: %s", thread.name, e)


def ready():
    """Have the thread that starts the others running. Its own start is waited for, so: before the first frame."""
    global _starter
    with _lock:
        if _starter is None:
            _starter = threading.Thread(target=_run, name="thread starter", daemon=True)
            _starter.start()


def start_soon(thread):
    """Start `thread`, a moment from now."""
    if _starter is None:
        ready()
    _waiting.put(thread)
