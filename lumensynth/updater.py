"""MagicLumenSynth's update check: the newest MagicLumenSynth release on GitHub.

Releases are tagged magiclumensynth-v<version>; only those tags are considered (newest_release),
and a draft is never offered. Which releases count depends on the running version
(offers_test_builds): below 1.0 the test builds (GitHub prereleases) count too, as every release
so far is one; from 1.0 on only official releases do. Releases up to 0.1.7 were published from scoobiekw/MagicMoireStudio,
which held both products; they stay there. Asset names (release.ps1 and host-release.yml attach them):
    MagicLumenSynth.exe, MagicLumenSynth-mac-arm64.zip, MagicLumenSynth-mac-x86_64.zip
Checksums come from GitHub's asset digests.

Updater runs the check on a background thread (at launch, and when asked), keeps what it found
for the page (GET /api/update) and keeps "check when the app starts" in the settings folder's
updates.json, on by default.

Adapted from Magic Moire Studio's updater.py (copied, not imported). The update is offered as a
link to its release page; installing in place, as Magic Moire Studio does on Windows, isn't here.
"""
import json
import os
import platform
import re
import sys
import threading
import urllib.request

from .store import read_json, write_json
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

    def __init__(self, folder=None, current=APP_VERSION, check=check):
        self.folder, self.current, self._check = folder, current, check
        self._lock = threading.Lock()
        self._info = {"current": current, "available": False, "checked": False, "checking": False,
                      "error": ""}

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
        "checking" and "check_on_start"."""
        with self._lock:
            out = dict(self._info)
        out["check_on_start"] = self.check_on_start
        return out

    def page(self):
        """The release page of the update found, or None (nothing newer)."""
        with self._lock:
            return (self._info.get("page") or self._info.get("url")) if self._info.get("available") else None
