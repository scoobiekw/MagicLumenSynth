"""Pre-flight for a projector session: list the displays as MagicLumenSynth sees them, and say
what would get in the way of a blend.

    python tools/list_displays.py                         # every display: number, name, size, Hz, scaling
    python tools/list_displays.py --expect 1920x1080 --projectors 3

The displays come from GLFW, as the projector windows (lumensynth/projectors.py) and Full Screen
outputs (lumensynth/screens.py) list them, numbered and named the same way: the numbers are View
> Projector window's and Identify screens'. Run it with the projectors connected and switched on,
the app closed or open (it opens no window).

It warns when:
- a display's Windows scaling isn't 100 % (a projector window still fills it, but the app's own
  window and the Mapping pane's px read differently; set 100 % for projectors);
- the projectors' refresh rates differ (their windows swap at different times: tearing between
  them, and frame-rate beats in motion across a blend);
- with --expect, a projector's mode isn't that size (the Mappings' Width and Height should be its
  native size, and Windows may have picked another);
- with --projectors, there are fewer displays than projectors plus the one the app runs on.

The first display is Windows' main display, where the app's own window usually is: the others
are taken as the projectors. Exit status 0 with no warnings, 1 with any, 2 when GLFW can't start.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth.screens import named  # noqa: E402


def size(text):
    w, _, h = text.lower().partition("x")
    try:
        return int(w), int(h)
    except ValueError:
        raise argparse.ArgumentTypeError(f"a size is WIDTHxHEIGHT, such as 1920x1080, not {text!r}")


def listed():
    """[(name, device, x, y, width, height, hz, scale)] as GLFW lists the displays, the main one first."""
    import glfw
    if not glfw.init():
        raise RuntimeError("GLFW didn't start")
    try:
        out = []
        for m in glfw.get_monitors() or []:
            name = glfw.get_monitor_name(m)
            name = name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)
            mode = glfw.get_video_mode(m)
            x, y = glfw.get_monitor_pos(m)
            device = glfw.get_win32_adapter(m) if sys.platform == "win32" else ""
            device = device.decode() if isinstance(device, bytes) else device
            sx, _ = glfw.get_monitor_content_scale(m)
            out.append((name, device, x, y, mode.size.width, mode.size.height, mode.refresh_rate, sx))
        return out
    finally:
        glfw.terminate()


def report(displays, expect=None, projectors=None):
    """(lines, warnings) for `displays` as listed() gives them."""
    lines = []
    for (n, d), raw in zip(enumerate(named([r[:7] for r in displays]), 1), displays):
        hz, scale = raw[6], raw[7]
        lines.append(f"{n}: {d.name}  {d.width} x {d.height}  {hz} Hz  scaling {round(scale * 100)} %  "
                     f"at ({d.x}, {d.y})  {d.device}".rstrip()
                     + ("  [main display]" if n == 1 else "  [projector?]"))
    warn = []
    for n, raw in enumerate(displays, 1):
        if abs(raw[7] - 1) > 0.01:
            warn.append(f"display {n} ({raw[0]}) is at {round(raw[7] * 100)} % scaling: set 100 % "
                        "(Settings > System > Display > Scale)")
    rest = displays[1:]
    if len({r[6] for r in rest}) > 1:
        warn.append("the projectors' refresh rates differ (" + ", ".join(f"{n}: {r[6]} Hz" for n, r in enumerate(rest, 2))
                    + "): set them all alike (Advanced display > Choose a refresh rate)")
    if expect:
        for n, r in enumerate(rest, 2):
            if (r[4], r[5]) != tuple(expect):
                warn.append(f"display {n} ({r[0]}) is {r[4]} x {r[5]}, not {expect[0]} x {expect[1]}: "
                            "set its native resolution (Display resolution), or the Mapping's Width and Height to match")
    if projectors is not None and len(rest) < projectors:
        warn.append(f"{len(displays)} display(s): {projectors} projector(s) and the app's own need {projectors + 1}. "
                    "Check the cables, the projectors' inputs, and Settings > System > Display > "
                    "Multiple displays > Extend these displays")
    return lines, warn


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--expect", type=size, help="each projector's native size, such as 1920x1080")
    ap.add_argument("--projectors", type=int, help="how many projectors should be connected")
    args = ap.parse_args(argv)
    try:
        displays = listed()
    except Exception as e:
        print(f"Couldn't list the displays: {e}", file=sys.stderr)
        return 2
    lines, warn = report(displays, args.expect, args.projectors)
    print("\n".join(lines) or "No displays found.")
    for w in warn:
        print("WARNING: " + w)
    if not warn:
        print("OK: nothing in the way.")
    return 1 if warn else 0


if __name__ == "__main__":
    sys.exit(main())
