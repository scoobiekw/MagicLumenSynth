"""Profile the app's page on a patch: start an own copy with it, open its page in a headless Edge or
Chrome, measure, and stop the copy.

    python tools/page_profile.py                                  # the Performance instrument
    python tools/page_profile.py --patch patches/video_rack.json --seconds 10
    python tools/page_profile.py --url http://127.0.0.1:8900      # a page already running: starts nothing

It prints:
  - render() per poll, mean and worst ms over --seconds of the page's own polls, and render's
    biggest parts (its panels' updates and its own functions; "other" is the rest: the instances'
    rows, labels and MIDI buttons);
  - the DOM writes of a redraw of an unchanged state, the page's element count and the layout reads
    render makes (each forces a restyle of the whole page; afterLayout's are after it), measured
    as the page redraw check (tests/test_lumensynth_page_redraw.py) measures them: both use
    tools/page_probe.py;
  - the node graph's frame times while the wheel zooms it.

The copy is tools/own_copy.ps1's: throwaway settings and ports of its own, so the user's copy and
settings are never touched; it is stopped with own_copy.ps1 -Stop, also when the profile fails.
Windows only, for own_copy.ps1 (with --url, anywhere an Edge or Chrome is).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request

import page_probe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWN_COPY = os.path.join(ROOT, "tools", "own_copy.ps1")
DEFAULT_PATCH = os.path.join(ROOT, "patches", "performance_instrument.json")


def powershell(*args, timeout=180):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", OWN_COPY, *args], capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, cwd=ROOT)


def start_copy(patch, python):
    """Start an own copy with `patch`: (its pid for -Stop, its page URL)."""
    if " " in patch:        # own_copy.ps1 splits -Extra at spaces
        sys.exit(f"own_copy.ps1 can't pass a patch path with a space in it: {patch}")
    args = ["-Extra", f"--patch {patch}"]
    if python:
        args += ["-Python", python]
    try:
        done = powershell(*args)
        out = done.stdout + done.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        m = re.search(r"^pid (\d+)", out, re.M)
        if m:
            stop_copy(int(m.group(1)))
        sys.exit("own_copy.ps1 took over 3 minutes to start a copy" + (", now stopped" if m else
                 ": one may still be running; its settings folder's owner file names it"))
    m = re.search(r"^pid (\d+)\s+page (\S+)", out, re.M)
    if not m:
        sys.exit(f"own_copy.ps1 didn't start a copy:\n{out}")
    return int(m.group(1)), m.group(2)


def stop_copy(pid):
    done = powershell("-Stop", str(pid), timeout=60)
    if done.returncode:
        print(f"!! own_copy.ps1 -Stop {pid}: {(done.stdout + done.stderr).strip()}", file=sys.stderr)


def instances(url):
    with urllib.request.urlopen(url.rstrip("/") + "/api/state", timeout=60) as r:
        return len(json.loads(r.read())["instances"])


def profile(url, seconds, top, browser=None):
    n = instances(url)
    print(f"page {url}: {n} instances")
    with page_probe.Browser(url, browser=browser) as page:
        page_probe.settle(page, n)
        drawn = page_probe.redraw(page)
        reads = page_probe.layout_reads(page)
        times = page_probe.profile_render(page, seconds)
        zoom = page_probe.zoom_frames(page)
    print(f"render per poll: mean {times['mean_ms']:.1f} ms, worst {times['worst_ms']:.1f} ms "
          f"({times['renders']} polls in {seconds:g} s)")
    for name, ms in times["parts"][:top]:
        print(f"   {ms:7.2f} ms  {name}")
    print(f"DOM writes per unchanged poll: {drawn['writes']}")
    print(f"elements: {drawn['elements']}")
    print(f"layout reads in render: {reads['reads']}")
    for where, n in reads["where"][:top]:
        print(f"   {n:5d}  {where}")
    if "error" in zoom:
        print(f"node graph zoom: {zoom['error']}")
    else:
        print(f"node graph zoom: frames mean {zoom['mean_ms']:.1f} ms, worst {zoom['worst_ms']:.1f} ms "
              f"({zoom['frames']} frames)")


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="page_profile", description=__doc__.split("\n\n")[0],
                                epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--patch", default=DEFAULT_PATCH, help="the patch to open (default: the Performance instrument)")
    p.add_argument("--url", help="profile a page already running at this URL instead of starting a copy")
    p.add_argument("--seconds", type=float, default=5.0, help="how long to time the page's polls (default 5)")
    p.add_argument("--top", type=int, default=8, help="how many of render's parts to list (default 8)")
    p.add_argument("--python", help="the Python own_copy.ps1 runs the app with (default: its own choice)")
    p.add_argument("--browser", help="the Edge or Chrome to run (default: the first one found)")
    return p.parse_args(argv)


def main(argv=None):
    opts = parse_args(argv)
    if (opts.browser or page_probe.find_browser()) is None:
        sys.exit("page_profile needs Edge or Chrome")
    if opts.url:
        profile(opts.url, opts.seconds, opts.top, opts.browser)
        return 0
    if sys.platform != "win32":
        sys.exit("page_profile starts its copy with tools/own_copy.ps1, on Windows: use --url elsewhere")
    pid, url = start_copy(os.path.abspath(opts.patch), opts.python)
    try:
        profile(url, opts.seconds, opts.top, opts.browser)
    finally:
        stop_copy(pid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
