"""MagicLumenSynth's update check: the newest MagicLumenSynth release on GitHub.

Releases are tagged magiclumensynth-v<version>; only those tags are considered (newest_release),
and a draft is never offered. Which releases count depends on the running version
(offers_test_builds): below 1.0 the test builds (GitHub prereleases) count too (every release
up to 0.3.01 was one, and release candidates still are); from 1.0 on only official releases do. Releases up to 0.1.7 were published from scoobiekw/MagicMoireStudio,
which held both products; they stay there. Asset names (release.ps1 and host-release.yml attach them):
    MagicLumenSynth.exe, MagicLumenSynth-mac-arm64.zip, MagicLumenSynth-mac-x86_64.zip
Checksums come from GitHub's asset digests.

Updater runs the check on a background thread (at launch, and when asked), keeps what it found
for the page (GET /api/update) and keeps "check when the app starts" in the settings folder's
updates.json, on by default.

Installing in place is for the Windows build (a frozen exe), as in Magic Moire Studio: the new
exe is downloaded beside the running one (.new), its SHA-256 checked against GitHub's digest, the
running exe renamed to .old (Windows allows that), the new one moved in, and the app stopped and
started again from it (restart). The .old copy is deleted at the next start (cleanup_old).
Elsewhere (the Mac build, running from source) the update is offered as a link to its release page.

Adapted from Magic Moire Studio's updater.py (copied, not imported).
"""
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.request

from .store import read_json
from .store import write_json
from .version import APP_VERSION

SOURCE = "github:scoobiekw/MagicLumenSynth"
USER_AGENT = f"MagicLumenSynth/{APP_VERSION}"
TAG_PREFIX = "magiclumensynth-v"
TAG = re.compile(r"^magiclumensynth-v\d")
TIMEOUT = 15
FIRST_OFFICIAL = (1, 0, 0, 1, 0)      # _ver("1.0.0"): from here on, test builds aren't offered
SETTINGS_FILE = "updates.json"        # {"check_on_start": bool}, in the settings folder


def _ver(s):
    """Comparable version: "0.2.0-rc.2" ranks after "0.2.0-rc.1" and before "0.2.0"."""
    m = re.match(r"\D*(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\W*rc\W*(\d+))?", str(s), re.I)
    if not m:
        return (0,)
    final = m.group(4) is None
    core = tuple(int(g or 0) for g in m.groups()[:3])
    return core + ((1, 0) if final else (0, int(m.group(4))))


def variant():
    """Which build this is: "windows", "mac" or "other" (no build to offer)."""
    return {"win32": "windows", "darwin": "mac"}.get(sys.platform, "other")


def _get(url, user_agent):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def _pick_asset(assets, var):
    names = {a["name"]: a for a in assets}
    if var == "windows":
        return names.get("MagicLumenSynth.exe")
    if var == "mac":
        arch = "arm64" if platform.machine() == "arm64" else "x86_64"
        return names.get(f"MagicLumenSynth-mac-{arch}.zip")
    return None


def offers_test_builds(current):
    """Whether test builds (GitHub prereleases) are offered to this version: only below 1.0
    (a 1.0 release candidate is below 1.0)."""
    return _ver(current) < FIRST_OFFICIAL


def newest_release(releases, current=APP_VERSION):
    """The newest MagicLumenSynth release in GitHub's release list that `current` may be offered
    (prereleases only while offers_test_builds(current); drafts never), or None."""
    test_builds = offers_test_builds(current)
    ours = [r for r in releases if TAG.match(r.get("tag_name") or "") and not r.get("draft")
            and (test_builds or not r.get("prerelease"))]
    return max(ours, key=lambda r: _ver(r["tag_name"][len(TAG_PREFIX):]), default=None)


def check(source=SOURCE, current=APP_VERSION, var=None, user_agent=USER_AGENT, fetch=None):
    """A dict describing the newest release and whether it's newer than current (never raises).
    fetch(url, user_agent) -> bytes asks GitHub (urllib by default; tests answer for it)."""
    var = var or variant()
    fetch = fetch or _get
    out = {"current": current, "available": False, "version": None, "notes": "", "page": None,
           "url": None, "sha256": None, "test_build": False, "error": ""}
    try:
        if not source.startswith("github:"):
            raise RuntimeError(f"update source must be github:owner/repo, not {source!r}")
        repo = source.split(":", 1)[1].strip().strip("/")
        rel = newest_release(json.loads(fetch(f"https://api.github.com/repos/{repo}/releases?per_page=100",
                                              user_agent)), current)
        if rel is None:
            raise RuntimeError(f"no MagicLumenSynth release in {repo}")
        out.update(version=rel["tag_name"][len(TAG_PREFIX):], notes=rel.get("body") or "",
                   page=rel.get("html_url"), test_build=bool(rel.get("prerelease")))
        asset = _pick_asset(rel.get("assets", []), var)
        if asset:
            out["url"] = asset["browser_download_url"]
            digest = asset.get("digest") or ""
            if digest.startswith("sha256:"):
                out["sha256"] = digest.split(":", 1)[1]
        out["available"] = _ver(out["version"]) > _ver(current)
    except Exception as e:
        out["error"] = f"Update check failed: {e}"
    return out


class Updater:
    """The update check as the app runs it: check_async() asks GitHub on a thread of its own (so
    nothing waits on the network), status() is what it found so far. folder: the settings
    folder, where "check when the app starts" is kept (None: not kept, on). check: what asks
    (updater.check by default; tests answer for it)."""

    def __init__(self, folder=None, current=APP_VERSION, check=check, exe=None, platform=sys.platform,
                 download=None):
        """exe: the running exe, for installing in place (None: not a frozen build, so no installing
        here); platform: sys.platform's value (installing in place is Windows-only); download(url,
        user_agent): a response to read the new exe from (urllib by default; tests give one)."""
        self.folder, self.current, self._check = folder, current, check
        self.exe = exe
        self.platform = platform
        self._download = download or _open
        self._lock = threading.Lock()
        self._info = {"current": current, "available": False, "checked": False, "checking": False,
                      "error": ""}
        self.progress = {"state": "idle", "pct": 0, "message": ""}
        self.restart_exe = None                 # set once a new exe is in place: restart() starts it

    @classmethod
    def for_this_app(cls, folder):
        """The Updater of the app running now: installs in place if it is a frozen build."""
        return cls(folder, exe=sys.executable if getattr(sys, "frozen", False) else None)

    @property
    def can_install(self):
        """Whether this build can install an update in place (the Windows exe)."""
        return self.exe is not None and self.platform == "win32"

    # ------------------------------------------------------------ the setting
    def _path(self):
        return None if self.folder is None else os.path.join(self.folder, SETTINGS_FILE)

    @property
    def check_on_start(self):
        """Whether the app checks when it starts (updates.json; on unless turned off)."""
        try:
            return self._path() is None or read_json(self._path(), {}).get("check_on_start") is not False
        except (OSError, ValueError):
            return True

    def set_check_on_start(self, on):
        if self._path() is not None:
            write_json(self._path(), {"check_on_start": bool(on)})

    # ------------------------------------------------------------ the check
    def check_async(self):
        """Start a check (unless one is running) and return at once."""
        with self._lock:
            if self._info["checking"]:
                return
            self._info["checking"] = True
        threading.Thread(target=self._run, name="update check", daemon=True).start()

    def _run(self):
        info = self._check(current=self.current)
        info.update(checked=True, checking=False)
        with self._lock:
            self._info = info

    def status(self):
        """What the last check found: check()'s dict, with "checked" (a check has finished),
        "checking", "check_on_start", "can_install" (this update can be installed in place) and
        "progress" ({"state": idle | downloading | installing | restarting | error, "pct",
        "message"})."""
        with self._lock:
            out = dict(self._info)
        out.update(check_on_start=self.check_on_start, progress=dict(self.progress),
                   can_install=bool(self.can_install and out.get("available") and out.get("url")
                                    and out.get("sha256")))
        return out

    def page(self):
        """The release page of the update found, or None (nothing newer)."""
        with self._lock:
            return (self._info.get("page") or self._info.get("url")) if self._info.get("available") else None

    # ------------------------------------------------------------ installing in place (Windows)
    def cleanup_old(self):
        """Delete the exe the last update left (.old) on a thread of its own: the old copy may
        still be exiting."""
        if self.exe is None or not os.path.exists(self.exe + ".old"):
            return

        def run():
            for _ in range(30):
                try:
                    os.remove(self.exe + ".old")
                    return
                except OSError:
                    time.sleep(0.5)
        threading.Thread(target=run, name="update cleanup", daemon=True).start()

    def install_async(self, on_ready):
        """Download and install the update found on a thread of its own; on_ready() once the new
        exe is in place (the app then stops, and restart() starts the new one). Raises
        RuntimeError if this update can't be installed here (the page offers the release page)."""
        st = self.status()
        if not st["can_install"]:
            raise RuntimeError("This update can't be installed here; download it from its release page.")
        if self.progress["state"] not in ("idle", "error"):
            raise RuntimeError("An update is already being installed.")
        self.progress = {"state": "downloading", "pct": 0, "message": "Downloading…"}
        threading.Thread(target=self._install, args=(st["url"], st["sha256"], on_ready),
                         name="update install", daemon=True).start()

    def _install(self, url, sha, on_ready):
        exe = self.exe
        new, old = exe + ".new", exe + ".old"
        try:
            h = hashlib.sha256()
            with self._download(url, USER_AGENT) as r, open(new, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if total:
                        self.progress.update(pct=round(100 * got / total),
                                             message=f"Downloading… {got >> 20} / {total >> 20} MB")
            if h.hexdigest().lower() != sha.lower():
                raise RuntimeError("The download failed its checksum check; nothing was changed.")
            self.progress.update(state="installing", pct=100, message="Installing…")
            if os.path.exists(old):
                os.remove(old)
            os.rename(exe, old)                 # Windows allows renaming a running exe
            try:
                os.rename(new, exe)
            except OSError:
                os.rename(old, exe)             # put the running one back
                raise
            self.restart_exe = exe
            self.progress.update(state="restarting", message="Restarting…")
            on_ready()
        except Exception as e:
            self.progress = {"state": "error", "pct": 0, "message": f"The update wasn't installed: {e}"}
            try:
                if os.path.exists(new):
                    os.remove(new)
            except OSError:
                pass

    def restart(self, args=(), popen=subprocess.Popen):
        """Start the new exe, once installed (the app has stopped), with `args`: the command line
        this one was started with, so it keeps its ports and the rest (the ports set in File >
        Settings it reads itself). False if there is none."""
        if not self.restart_exe:
            return False
        # A PyInstaller one-file app mustn't hand its own runtime variables to the new copy, or
        # the new copy tries to use our temporary folder.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        popen([self.restart_exe, *args], close_fds=True, env=env, cwd=os.path.dirname(self.restart_exe))
        return True


def _open(url, user_agent):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": user_agent}),
                                  timeout=TIMEOUT)
