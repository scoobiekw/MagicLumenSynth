"""Play the app as at a show, with nobody there, and say how many frames were late (tools/laptop_test.ps1, step 7).

    python tools/play_itself.py --out results            # 30 fps, then with the imported generators at half size, then with empty Viewers
    python tools/play_itself.py --out results --rates 30 --seconds 60 --patch show.json

A rate is a number of fps, or auto for Automatic, and after it what is different in that run: "-no-spare" has File >
Settings > Full Screen's spare frame switched off, "-half" draws every imported shader with nothing patched into it
at Half size and "-no-viewers" has nothing wired into a Viewer, so that the side of the crossfader that is off air
isn't drawn for one (both in the run's copy of the patch), and "-card", last, reads an NVIDIA card's clocks five times a second
into `graphics card 30-card.csv`, say, and sums them up. For each it starts the app from this checkout on a copy of your settings folder, so your settings,
your patch and your logs stay as they are. Once the app has settled, it holds still for 10 s and moves the
crossfader from end to end for 20 s, in turn, over OSC as a controller does. Then it quits the app, keeps the
run's logs in the results folder and adds its figures to `played itself.txt`. The app has to be closed first:
the copies use its ports. Each Full Screen that is on shows on its display, as at the show."""
import argparse
import collections
import contextlib
import ctypes
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "http://127.0.0.1:{}"
STILL, FADE, SWEEP = 10.0, 20.0, 4.0    # seconds: held still, crossfading, one way from end to end
HZ = 30                                 # OSC messages a second while fading, about a tablet's
SETTLE = 25.0                           # seconds after the page answers that aren't counted, and on to a full minute
CLOSE = 60.0                            # seconds the app gets to close by itself
NO_SPARE, HALF, NO_VIEWERS, CARD = "-no-spare", "-half", "-no-viewers", "-card"     # after a rate: see above
RATE = re.compile(r"(25|30|50|60|auto)(-no-spare)?(-half)?(-no-viewers)?(-card)?")
CARD_READ = "timestamp,pstate,clocks.gr,clocks.mem,utilization.gpu,power.draw,temperature.gpu,clocks_throttle_reasons.active"
START = 240.0                           # seconds to wait for a first start, which compiles every shader

LATE = re.compile(r"\S+ \S+\s+frame \d+: ([\d.]+) of ([\d.]+) ms, CPU \S+ \| cause: (.*?)(?: \||$)")
MORE = re.compile(r"\S+ \S+\s+and (\d+) more late frames this minute: (.*?)\. The worst")
SHOWN = re.compile(r"(\d+) frames in [\d.]+ s, usually up \d+ refresh\w*; (\d+) uneven .*?(\d+) never shown")
AUTOMATIC = re.compile(r"Automatic: (\d+) fps")


def osc(address, value):
    """An OSC message with one float."""
    def text(s):
        s = s.encode() + b"\0"
        return s + b"\0" * (-len(s) % 4)
    return text(address) + text(",f") + struct.pack(">f", value)


def crossfader(patch):
    """(instance, parameter) of the patch's crossfader: the Perform control called that, else a parameter that is."""
    for row in patch.get("perform", []):
        if str(row.get("name") or "").lower() == "crossfader" and "param" in row:
            return tuple(row["param"])
    for i in patch.get("instances", []):
        if "crossfade" in i.get("params", {}) and "crossfader" in i["id"]:
            return i["id"], "crossfade"
    raise SystemExit("the patch has no crossfader: name one with --move instance/parameter")


def position(t):
    """Where the crossfader is `t` seconds in, or None while it holds still."""
    t %= STILL + FADE
    if t < STILL:
        return None
    way = (t - STILL) / SWEEP % 2.0
    return way if way <= 1.0 else 2.0 - way


def figures(late, present, app, since):
    """What the logs' lines (lists of text) say from `since` ("YYYY-MM-DD HH:MM:SS") on, as a dict. `since` is the start of
    a minute, as play() has it: late frames the log only counted come a minute at a time, stamped without seconds."""
    causes, longest = collections.Counter(), 0.0
    for line in late:
        if line.startswith("==") or line[:16] < since[:16]:
            continue
        if m := LATE.match(line):
            causes[re.sub(r" [\d.]+( \(usually.*)?$", "", m[3])] += 1
            longest = max(longest, float(m[1]))
        elif m := MORE.match(line):
            for part in re.split(r", (?=[^,]*\d+(?:,|$))", m[2]):
                if p := re.match(r"(.*) (\d+)$", part.strip()):
                    causes[p[1]] += int(p[2])
    shown = [tuple(map(int, m.groups())) for line in present if line[:19] >= since and (m := SHOWN.search(line))]
    return {"late": sum(causes.values()), "causes": causes.most_common(6), "longest_ms": longest,
            "shown": sum(s[0] for s in shown), "uneven": sum(s[1] for s in shown), "never_shown": sum(s[2] for s in shown),
            "rate_changes": [(line[11:19], int(m[1])) for line in app if line[:19] >= since and (m := AUTOMATIC.search(line))]}


def halved(patch):
    """Switch Half size on for the imported shaders that draw from nothing, the heaviest boxes of most patches: their ids."""
    fed = {w["to"][0] for w in patch.get("wires", [])}
    found = [i for i in patch.get("instances", []) if i["module"].startswith(("shadertoy_", "isf_")) and i["id"] not in fed
             and i.get("params", {}).get("half_size") is False]
    for i in found:
        i["params"]["half_size"] = True
    return [i["id"] for i in found]


def unwatched(patch):
    """Take every wire into a Viewer out of the patch: the ids of the Viewers that had one."""
    viewers = {i["id"] for i in patch.get("instances", []) if i["module"] == "viewer"}
    wired = [w["to"][0] for w in patch.get("wires", []) if w["to"][0] in viewers]
    patch["wires"] = [w for w in patch.get("wires", []) if w["to"][0] not in viewers]
    return wired


def card_sentence(path):
    """The graphics card's readings in `path` in words: its load, heat and clock, and when heat slowed it to a crawl."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            cells = [c.strip() for c in line.split(",")]
            try:
                rows.append((cells[0].split()[1], *(float(cells[k].split()[0]) for k in (2, 4, 5, 6))))
            except (IndexError, ValueError):            # the heading, a line cut short, or [N/A]
                continue
    rows = rows[len(rows) // 6:]                        # without the start
    if not rows:
        return "  the graphics card gave no readings"
    clock, load, power, heat = (sorted(r[k] for r in rows) for k in (1, 2, 3, 4))
    middle = clock[len(clock) // 2]
    slow = [r[0] for r in rows if r[1] < 0.75 * middle]
    return (f"  the graphics card: {load[len(load) // 2]:.0f}% busy, {middle:.0f} MHz, {power[len(power) // 2]:.0f} W, up to {heat[-1]:.0f} C; "
            + (f"under three quarters of its clock in {len(slow)} of {len(rows)} readings, first at {slow[0][:8]}" if slow
               else "its clock never dropped far"))


def sentence(name, f, frames):
    """`figures` in words, with the frames drawn meanwhile."""
    share = f"{100 * f['late'] / frames:.1f}%" if frames else "?"
    lines = [f"{name}: {frames} frames, {f['late']} late ({share}), the longest {f['longest_ms']:.0f} ms"]
    if f["shown"]:
        lines.append(f"  on the display: {f['uneven']} of {f['shown']} frames up unevenly "
                     f"({100 * f['uneven'] / f['shown']:.1f}%), {f['never_shown']} never shown")
    else:
        lines.append("  no Full Screen was showing, so its display wasn't counted")
    if name == "auto":
        lines.append(f"  the rate changed {len(f['rate_changes'])} times: "
                     + ", ".join(f"{at} {fps}" for at, fps in f["rate_changes"][:12]))
    return "\n".join(lines + [f"  {n:5d}  {cause}" for cause, n in f["causes"]])


def copy_settings(source, to):
    """A copy of the settings folder without its logs; a file that can't be read is left out."""
    def copy(a, b):
        try:
            shutil.copy2(a, b)
        except OSError as e:
            print(f"  left out {os.path.basename(a)}: {e.strerror}")
    shutil.copytree(source, to, ignore=lambda folder, names: ["logs"] if folder == source else [], copy_function=copy)


def lines_of(folder, name):
    found = []
    for n in (f"{name}.1", name):                       # the one before, if the log was started again
        if os.path.isfile(p := os.path.join(folder, n)):
            with open(p, encoding="utf-8", errors="replace") as f:
                found += f.read().splitlines()
    return found


def post(port, path, doc):
    request = urllib.request.Request(URL.format(port) + path, json.dumps(doc).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as r:
        return json.loads(r.read() or b"null")


def frame_now(port, address, value):
    """The number of the frame the app is on: what it answers to a control, here the crossfader where it already is."""
    return post(port, "/api/control", {"address": address, "args": [value]})["frame"]


def keep(settings, name, **values):
    """Change `values` in the settings file `name`, and leave the rest of it."""
    path = os.path.join(settings, name)
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        kept = {}
    with open(path, "w", encoding="utf-8") as f:
        json.dump({**kept, **values}, f)


@contextlib.contextmanager
def watching(path, command=("nvidia-smi", "--format=csv", "-lms", "200", f"--query-gpu={CARD_READ}")):
    """The graphics card's readings in the file `path` meanwhile; without nvidia-smi it says so and nothing is read."""
    with open(path, "w", encoding="utf-8") as out:
        try:
            smi = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            smi = None
            print(f"  the graphics card can't be read: {e}", flush=True)
        try:
            yield
        finally:
            if smi is not None:
                smi.terminate()
                smi.wait(10)


def play(args, rate, patch, move, work):
    """One run at `rate`: its figures, and the frames drawn while it was counted."""
    settings = os.path.join(work, f"settings {rate}")
    copy_settings(args.settings, settings)
    fps = rate.split("-")[0]
    keep(settings, "frame_rate.json", rate=fps if fps == "auto" else int(fps))
    keep(settings, "full_screen.json", spare=NO_SPARE not in rate)
    command = [sys.executable, "-m", "lumensynth", "--patch", patch, "--port", str(args.port), "--osc-port", str(args.osc_port),
               *args.app]
    print(f"\n{rate}: starting the app. Its window and your picture will show.", flush=True)
    with open(os.path.join(args.out, f"app messages {rate}.txt"), "w", encoding="utf-8") as said:
        app = subprocess.Popen(command, cwd=ROOT, env={**os.environ, "LUMENSYNTH_CONFIG_DIR": settings},
                               stdout=said, stderr=subprocess.STDOUT)
        try:
            address, at, since, began = f"/lumensynth/{move[0]}/{move[1]}", 0.0, None, time.monotonic()
            while True:
                if app.poll() is not None:
                    raise SystemExit(f"the app stopped as it started (exit {app.returncode}): see {said.name}")
                try:
                    frame_now(args.port, address, at)
                    break
                except (OSError, ValueError, KeyError, TypeError):      # not serving yet, or no frame has run
                    if time.monotonic() - began > START:
                        raise SystemExit(f"the app didn't start in {START:.0f} s: see {said.name}") from None
                    time.sleep(1.0)
            print(f"  ready after {time.monotonic() - began:.0f} s; playing for {args.seconds + SETTLE:.0f} s or up to a minute more", flush=True)
            out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            t0, end = time.monotonic(), math.inf
            while (t := time.monotonic() - t0) < end:
                if since is None and t >= SETTLE and time.localtime().tm_sec == 0:
                    first, since, end = frame_now(args.port, address, at), time.strftime("%Y-%m-%d %H:%M:00"), t + args.seconds
                if (to := position(t)) is not None:
                    at = to
                    out.sendto(osc(address, at), ("127.0.0.1", args.osc_port))
                if app.poll() is not None:
                    raise SystemExit(f"the app stopped by itself (exit {app.returncode}): see {said.name}")
                time.sleep(1 / HZ)
            frames = frame_now(args.port, address, at) - first
            post(args.port, "/api/quit", {})
            try:
                app.wait(CLOSE)                         # it writes the last lines of its logs as it closes
            except subprocess.TimeoutExpired:           # what it wrote until now still counts
                print(f"  the app was still closing after {CLOSE:.0f} s, so it is stopped", flush=True)
        finally:
            if app.poll() is None:                      # this run's own app, and what it started
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(app.pid)] if os.name == "nt" else
                               ["kill", str(app.pid)], capture_output=True)
                app.wait(30)
            logs = os.path.join(settings, "logs")
            if os.path.isdir(logs):
                shutil.copytree(logs, os.path.join(args.out, f"logs {rate}"), dirs_exist_ok=True)
    return figures(*(lines_of(logs, n) for n in ("late-frames.log", "present.log", "lumensynth.log")), since), frames


def rate_of(text):
    if not RATE.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} isn't a rate such as 30, auto or 30-half-card")
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="the results folder")
    ap.add_argument("--settings", default=os.path.join(os.environ.get("APPDATA", ""), "MagicLumenSynth"),
                    help="the settings folder to copy (default: yours)")
    ap.add_argument("--patch", help="the patch to play (default: the one last open)")
    ap.add_argument("--rates", nargs="+", default=["30-card", "30-half-card", "30-no-viewers-card"], type=rate_of)
    ap.add_argument("--seconds", type=float, default=120.0, help="seconds counted at each rate")
    ap.add_argument("--move", help="what to move, as instance/parameter (default: the patch's crossfader)")
    ap.add_argument("--port", type=int, default=8775)
    ap.add_argument("--osc-port", type=int, default=9010)
    ap.add_argument("--app", nargs=argparse.REMAINDER, default=[], help="the rest goes to the app, such as --no-window")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    source = args.patch or os.path.join(args.settings, "last_patch.json")
    with open(source, encoding="utf-8-sig") as f:
        move = tuple(args.move.split("/")) if args.move else crossfader(json.load(f))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("", args.osc_port))
        except OSError:
            raise SystemExit("another program has the app's OSC port: close LumenSynth first") from None
    if os.name == "nt":                                 # no sleep and no dark display while nobody is there
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x1 | 0x2)
    work, text = tempfile.mkdtemp(prefix="lumen-plays-itself-"), []
    try:
        patch = shutil.copy2(source, os.path.join(work, "patch.json"))
        for rate in args.rates:
            card, played = os.path.join(args.out, f"graphics card {rate}.csv"), patch
            if HALF in rate or NO_VIEWERS in rate:
                with open(patch, encoding="utf-8-sig") as file:
                    doc = json.load(file)
                if HALF in rate:
                    print(f"\n{rate}: at half size: {', '.join(halved(doc)) or 'nothing'}", flush=True)
                if NO_VIEWERS in rate:
                    print(f"\n{rate}: Viewers left empty: {', '.join(unwatched(doc)) or 'none'}", flush=True)
                played = os.path.join(work, f"patch {rate}.json")
                with open(played, "w", encoding="utf-8") as file:
                    json.dump(doc, file)
            with watching(card) if rate.endswith(CARD) else contextlib.nullcontext():
                f, frames = play(args, rate, played, move, work)
            text.append(sentence(rate, f, frames))
            if rate.endswith(CARD):
                text[-1] += "\n" + card_sentence(card)
            print(text[-1], flush=True)
    finally:
        with open(os.path.join(args.out, "played itself.txt"), "w", encoding="utf-8") as f:
            f.write("\n\n".join(text) + "\n")
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
