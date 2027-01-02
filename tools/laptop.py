"""Build this commit and try it on the show laptop from here, with nobody at the laptop.

    python tools/laptop.py             # build the exe, put it on the laptop, check it starts, let the app play itself
    python tools/laptop.py exe         # the same without the playing (about 11 minutes less)
    python tools/laptop.py play        # the app plays itself from this commit's code, no exe
    python tools/laptop.py script      # this commit's own tools/on_laptop.py, run there as
                                       #   python tools/on_laptop.py <folder for its results> <the laptop's patch>
    python tools/laptop.py build       # the exe alone, on GitHub; the laptop isn't used
    python tools/laptop.py --status    # whether the laptop is there

It pushes the commit to a branch of its own (laptop/...), which starts .github/workflows/laptop.yml, waits for it, puts
the results in dist/laptop/<time>/ of the main checkout, and deletes the branch and the results from GitHub. The
laptop waits until nobody has touched it for 5 minutes, and doesn't start while LumenSynth or Resolume is open there.
A laptop that is away for --away minutes ends the run: nothing is left waiting to start at a show. With --wait the
commit isn't even pushed until the laptop is there. Several sessions may start this: each waits until the laptop is
done with the one before it (GitHub itself would keep only one waiting, and drop the others).

The results are encrypted on the laptop (this repo is public). Their key is dist/laptop-link/key.pem of the main checkout,
which goes with tools/laptop_results.pem; `--new-key` makes both, and the .pem in tools/ is then committed.
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile

try:
    import msvcrt
except ImportError:         # not Windows: only the tests read this there
    msvcrt = None

REPO = "scoobiekw/MagicLumenSynth"
LABEL = "show-laptop"
KINDS = ("all", "exe", "play", "script", "build")
HERE = os.path.dirname(os.path.abspath(__file__))
OWN = os.path.join(HERE, "on_laptop.py")
CERT = os.path.join(HERE, "laptop_results.pem")


def run(*command, **more):
    return subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8", **more).stdout.strip()


def gh(path, *more):
    out = run("gh", "api", f"repos/{REPO}/{path}", *more)
    return json.loads(out) if out else None


def main_checkout():
    return os.path.dirname(run("git", "-C", HERE, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def key_path():
    return os.path.join(main_checkout(), "dist", "laptop-link", "key.pem")


def openssl():
    """Git's own openssl, which every computer with Git for Windows has."""
    if os.name != "nt":
        return "openssl"
    return os.path.join(run("git", "--exec-path"), "..", "..", "bin", "openssl.exe")


def new_key(key, cert):
    os.makedirs(os.path.dirname(key), exist_ok=True)
    run(openssl(), "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650", "-subj", "/CN=LumenSynth laptop results",
        "-keyout", key, "-out", cert, stdin=subprocess.DEVNULL)


def decrypt(sealed, key, cert, folder):
    """Open the laptop's results into `folder`."""
    with tempfile.TemporaryDirectory() as work:
        opened = os.path.join(work, "results.zip")
        run(openssl(), "cms", "-decrypt", "-binary", "-inform", "DER", "-in", sealed, "-recip", cert, "-inkey", key, "-out", opened)
        with zipfile.ZipFile(opened) as z:
            z.extractall(folder)


def laptop():
    """The laptop's runner, or None while it has no label of its own."""
    runners = gh("actions/runners")["runners"]
    return next((r for r in runners if LABEL in {lab["name"] for lab in r["labels"]}), None)


def status():
    r = laptop()
    if r is None:
        return f"no runner has the label {LABEL}"
    return "the laptop is " + ("busy with a job" if r["busy"] else "there" if r["status"] == "online" else "away")


@contextlib.contextmanager
def turn(path, pause=15):
    """Hold the laptop until this ends, however it ends; waits for whoever holds it (the sessions are all on this PC)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+b") as f:
        said = False
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if not said:
                    print(f"{time.strftime('%H:%M:%S')} waiting: another session has the laptop", flush=True)
                    said = True
                time.sleep(pause)
        yield


def come(hours, pause=45):
    """Whether the laptop is there, or comes within `hours`."""
    until = time.monotonic() + hours * 3600
    while True:
        try:
            there = laptop()
        except subprocess.CalledProcessError:       # GitHub didn't answer: asked again
            there = None
        if there and there["status"] == "online":
            return True
        if time.monotonic() >= until:
            return False
        time.sleep(pause)


def jobs(run_id):
    return {j["name"]: j for j in gh(f"actions/runs/{run_id}/jobs")["jobs"]}


def follow(branch, away):
    """Wait for the branch's run: its id and how it ended. Ended here if the laptop doesn't take it in `away` minutes."""
    run_id, said, waiting = None, {}, None
    while True:
        if run_id is None:
            runs = gh(f"actions/runs?branch={branch}")["workflow_runs"]
            run_id = runs[0]["id"] if runs else None
        else:
            now = jobs(run_id)
            for name, job in now.items():
                state = job["conclusion"] or job["status"]
                if said.get(name) != state:
                    said[name] = state
                    print(f"{time.strftime('%H:%M:%S')} {name}: {state}", flush=True)
            there = now.get("On the show laptop")
            queued = there is not None and there["status"] == "queued"
            waiting = (waiting or time.monotonic()) if queued else None
            if waiting and time.monotonic() - waiting > away * 60:
                gh(f"actions/runs/{run_id}/cancel", "-X", "POST")
                return run_id, "the laptop didn't take it"
            whole = gh(f"actions/runs/{run_id}")
            if whole["status"] == "completed":
                return run_id, whole["conclusion"]
        time.sleep(15)


def fetch(run_id, folder):
    """The results, opened in `folder`, and gone from GitHub; None without any."""
    found = [a for a in gh(f"actions/runs/{run_id}/artifacts")["artifacts"] if a["name"] == "results"]
    if not found:
        return None
    with tempfile.TemporaryDirectory() as work:
        run("gh", "run", "download", str(run_id), "--repo", REPO, "--name", "results", "--dir", work)
        decrypt(os.path.join(work, "results.bin"), key_path(), CERT, folder)
    gh(f"actions/artifacts/{found[0]['id']}", "-X", "DELETE")
    return folder


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", nargs="?", choices=KINDS, default="all")
    ap.add_argument("--away", type=float, default=30.0, help="minutes to wait for a laptop that isn't there")
    ap.add_argument("--wait", type=float, default=0.0, metavar="HOURS", help="wait this long for the laptop before anything starts")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--new-key", action="store_true")
    args = ap.parse_args(argv)
    if args.new_key:
        new_key(key_path(), CERT)
        print(f"the key is in {key_path()}; commit {CERT}")
        return 0
    if args.status:
        print(status())
        return 0
    if args.kind != "build":
        if not os.path.exists(key_path()):
            raise SystemExit("the key to the results isn't here: see --help")
        if laptop() is None:
            raise SystemExit(status())
    if args.kind == "script" and not os.path.exists(OWN):
        raise SystemExit("write tools/on_laptop.py first: see --help")
    if run("git", "status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("commit first: the laptop gets the commit, not the files")
    sha = run("git", "rev-parse", "HEAD")
    if args.kind == "build":
        return send(args, sha)
    with turn(os.path.join(os.path.dirname(key_path()), "turn.lock")):
        if args.wait and not come(args.wait):
            print(status())
            return 4
        return send(args, sha)


def text_of(path):
    """What a results file says: PowerShell writes UTF-16, Python UTF-8."""
    with open(path, "rb") as f:
        raw = f.read()
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace").replace("\r\n", "\n")


def send(args, sha):
    """Push `sha`, wait for what it starts, and bring its results back."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    branch = f"laptop/{args.kind}-{stamp}"
    run("git", "push", "--quiet", f"https://github.com/{REPO}.git", f"{sha}:refs/heads/{branch}")
    print(f"{time.strftime('%H:%M:%S')} started {sha[:8]} ({args.kind})", flush=True)
    try:
        run_id, how = follow(branch, args.away)
        print(f"{time.strftime('%H:%M:%S')} {how}: https://github.com/{REPO}/actions/runs/{run_id}")
        folder = None if args.kind == "build" else fetch(run_id, os.path.join(main_checkout(), "dist", "laptop", stamp))
    finally:
        gh(f"git/refs/heads/{branch}", "-X", "DELETE")
    if folder:
        print(f"results: {folder}")
        for where, _, names in os.walk(folder):
            for name in {"played itself.txt", "script.txt"} & set(names):
                print(re.sub(r"\n{3,}", "\n\n", text_of(os.path.join(where, name))).strip())
    return 0 if how == "success" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")        # a console that can't show a character still gets the rest
    sys.exit(main())
