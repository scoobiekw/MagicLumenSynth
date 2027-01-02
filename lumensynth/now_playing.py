"""Now playing (scoobiekw/MagicLumenSynth#905): the Media that are running, each with its name,
where it shows, its total run time and the time remaining, so others in a production can call
their cues by it. The app's Now playing pane and the read-only page others open
(now_playing_page.py) show the same list, read here once for all of them.

    lines(graph) -> [{"id", "name", "file", "on_air", "where", "total", "remaining", "state", "loop", "backwards"}]

- On air first (in the patch's order), whatever they are doing, then those playing on off air.
  A bypassed one shows nothing: off air. One waiting off air (Media's off_air stop or pause), or paused there, isn't running: left out.
  So is a still, or a file that won't open: it has no time.
- "name": the instance's, or its file's where the instance was never named ("Media 2"); "file":
  the file's name, never its folder, since the page goes to other people.
- "where": the side of the Mixer nearest the Output ("Side A"), or the Bus router's bus, then the
  Outputs' names. A sound file has no picture: it is on air while it is heard, at "Sound".
- "total" and "remaining": seconds at the speed it plays at now, Media's Measurements
  (media.Transport.measures). "remaining" counts to the end it is heading for: the end of this
  loop for a loop, where it turns for a ping-pong.
- "state": "playing", "paused" (or at speed 0), "stopped" (paused at its start), "ended" (a once
  at its end, or the show it follows has left it behind) or "waiting" (the show it follows is on
  its way to it, forwards or backwards).

It costs a frame next to nothing: each Media leaves its times in one dict as it ticks
(MediaService.playing_now), and the way from the Outputs is the tally's own walk (Graph.sent). Both
are new objects each frame, never changed after, so lines() runs on the asking thread and takes no
lock, and Reader reads them at most once each EVERY s however many ask.

    timers(graph) -> [{"id", "name", "remaining", "message"}]

The patch's Countdowns, for the stage timer page (page/timer.html): the seconds to each one's target,
0 from there on, and its end message. They are worked out from the clock as they are read, not from the last frame, so
they stay right while frames are held up. One whose target isn't a time is left out.

    time_of_day() -> seconds since midnight, local

The same page's clock: this computer's, so it agrees with the Countdowns whatever the device's says.
"""
import functools
import logging
import os
import re
import threading
import time

from . import bus_router

log = logging.getLogger(__name__)

EVERY = 0.25                # s between readings, for every viewer together: the page counts on between them
SOUND = "Sound"
UNNAMED = re.compile(r"media( ?\d+)?", re.I)        # a name the app gave


@functools.lru_cache(maxsize=256)
def _named(name, path, sequence):
    """(what a Media called `name` is shown as, its file's name)."""
    file = os.path.basename(re.sub(r"[\\/]+$", "", path).replace("\\", "/"))
    return (file if sequence else os.path.splitext(file)[0]) if UNNAMED.fullmatch(name) else name, file


def times(name, path, m, t, measured, playing, show_rate, outside, held, sound, bypassed):
    """What MediaService leaves for lines() each frame, or None for a Media with no time: `m` its
    media.Media, `t` its media.Transport and `measured` its measures(); `playing`: whether it is
    asked to play; `outside`, `held`, `bypassed` as MediaService._publish's; `sound`: it is a sound file, turned up."""
    if m.duration <= 0:
        return None
    shown, file = _named(name, path, m.kind == "sequence")
    if t.loop == "once" and measured["remaining"] == 0:
        state = "ended"
    elif not playing:
        state = "stopped" if t.position == t.start() else "paused"
    elif outside:
        state = outside
    else:
        state = "playing" if t.rate and show_rate and t.span > 0 else "paused"
    return {"name": shown, "file": file, "total": measured["total"], "remaining": measured["remaining"], "state": state, "loop": t.loop,
            "backwards": (t.heading() > 0) != (show_rate >= 0), "held": bool(held), "audio": m.kind == "audio", "sound": sound,
            "bypassed": bypassed}


def lines(graph):
    """The running Media (the module docstring), from any thread."""
    if graph is None:
        return []
    instances = list(graph.instances.values())
    shown, aired, off = where(graph), [], []
    for inst in instances:
        now = next((s.playing_now for s in inst.services if "media" in inst.manifest.services and hasattr(s, "playing_now")), None)
        if now is None:
            continue
        now = dict(now)
        held, audio, sound, bypassed = (now.pop(k) for k in ("held", "audio", "sound", "bypassed"))
        running = now["state"] == "playing" and not held
        places = ([SOUND] if sound and running else []) if audio else [] if bypassed else shown.get(inst.id, [])
        if places:
            aired.append({"id": inst.id, **now, "on_air": True, "where": places})
        elif running:
            off.append({"id": inst.id, **now, "on_air": False, "where": []})
    return aired + off


def timers(graph):
    """The patch's Countdowns (the module docstring), from any thread."""
    out = []
    for inst in list(graph.instances.values()) if graph is not None else ():
        for s in inst.services:
            now = getattr(s, "timer_now", None)
            if now is not None:
                out.append({"id": inst.id, "name": now["name"], "remaining": max(0.0, now["at"] - s.clock()),
                            "message": now["message"]})
    return out


def time_of_day(now=None):
    """Seconds since midnight on this computer's clock, local time (`now`: seconds since the epoch)."""
    now = time.time() if now is None else now
    t = time.localtime(now)
    return t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec + now % 1


def where(graph):
    """{instance id: [its sides and buses, then the Outputs it reaches]} of everything an Output sends."""
    sent, instances = graph.sent, dict(graph.instances)
    sides, outputs = {}, {}
    for out in [i for i in instances.values() if i.send is not None and (i.id, None) in sent]:
        todo, seen = [((out.id, None), "")], set()
        while todo:
            key, side = todo.pop()
            inst = instances.get(key[0])
            if (key, side) in seen or inst is None:
                continue
            seen.add((key, side))
            if side:
                sides.setdefault(inst.id, set()).add(side)
            names = outputs.setdefault(inst.id, [])
            if out.name not in names:
                names.append(out.name)
            bus = bus_router.BUS_NAMES.get(key[1]) if bus_router.is_bus_router(inst) else None
            for port, wire in sent.get(key, {}).items():
                todo.append((wire, side or bus or _side(inst, port)))
    return {iid: sorted(sides.get(iid, ()), key=lambda s: (s in bus_router.BUS_NAMES.values(), s)) + names
            for iid, names in outputs.items()}


def _side(inst, port):
    """"Side A" for a Mixer's input a, "" for any other module's."""
    return next((f"Side {p.name}" for p in inst.manifest.inputs if p.id == port), "") if inst.manifest.id == "mixer" else ""


class Reader:
    """lines() and timers() of the host `host()` gives now, read at most once each EVERY s for everyone."""

    def __init__(self, host, now=time.monotonic):
        self.host, self.now = host, now
        self._lock = threading.Lock()
        self._at, self._lines, self._timers = None, [], []

    def read(self):
        """{"age": seconds since they were read, "lines", "timers", "clock": time_of_day()}."""
        with self._lock:
            now = self.now()
            if self._at is None or now - self._at >= EVERY:
                host = self.host()
                try:
                    graph = host.graph if host is not None else None
                    self._lines, self._timers = lines(graph), timers(graph)
                except Exception:               # a live edit half-way through, say: the next reading has it
                    log.exception("now playing")
                self._at = now
            return {"age": now - self._at, "lines": self._lines, "timers": self._timers, "clock": time_of_day()}
