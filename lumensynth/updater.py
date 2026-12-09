"""MagicLumenSynth's update check: the newest MagicLumenSynth release on GitHub.

Releases are tagged magiclumensynth-v<version> and are all GitHub prereleases for now, so the
check includes prereleases and only considers those tags (newest_release); other tags, and
drafts, are never offered. Releases up to 0.1.7 were published from scoobiekw/MagicMoireStudio,
which held both products; they stay there. Asset names (release.ps1 and host-release.yml attach them):
    MagicLumenSynth.exe, MagicLumenSynth-mac-arm64.zip, MagicLumenSynth-mac-x86_64.zip
Checksums come from GitHub's asset digests.

Adapted from Magic Moire Studio's updater.py (copied, not imported). The check is what's here so
far; installing in place, as Magic Moire Studio does on Windows, comes with the page's update UI.
"""
import json
import platform
import re
import sys
import urllib.request

from .version import APP_VERSION

SOURCE = "github:scoobiekw/MagicLumenSynth"
USER_AGENT = f"MagicLumenSynth/{APP_VERSION}"
TAG_PREFIX = "magiclumensynth-v"
TAG = re.compile(r"^magiclumensynth-v\d")
TIMEOUT = 15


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


def newest_release(releases):
    """The newest MagicLumenSynth release in GitHub's release list (prereleases included,
    drafts not), or None."""
    ours = [r for r in releases if TAG.match(r.get("tag_name") or "") and not r.get("draft")]
    return max(ours, key=lambda r: _ver(r["tag_name"][len(TAG_PREFIX):]), default=None)


def check(source=SOURCE, current=APP_VERSION, var=None, user_agent=USER_AGENT, fetch=None):
    """A dict describing the newest release and whether it's newer than current (never raises).
    fetch(url, user_agent) -> bytes asks GitHub (urllib by default; tests answer for it)."""
    var = var or variant()
    fetch = fetch or _get
    out = {"current": current, "available": False, "version": None, "notes": "", "page": None,
           "url": None, "sha256": None, "error": ""}
    try:
        if not source.startswith("github:"):
            raise RuntimeError(f"update source must be github:owner/repo, not {source!r}")
        repo = source.split(":", 1)[1].strip().strip("/")
        rel = newest_release(json.loads(fetch(f"https://api.github.com/repos/{repo}/releases?per_page=100",
                                              user_agent)))
        if rel is None:
            raise RuntimeError(f"no MagicLumenSynth release in {repo}")
        out.update(version=rel["tag_name"][len(TAG_PREFIX):], notes=rel.get("body") or "",
                   page=rel.get("html_url"))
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
