"""Update checks and Windows self-update for Magic Moire Studio.

Update source (settings "update_source"):
  github:owner/repo   the newest GitHub release tagged v<digit> that isn't a draft or a
                      prerelease (newest_release). Other tags, such as MagicLumenSynth's
                      magiclumensynth-v* (from when this repo also held it), are not ours. Asset names:
                        MagicMoireStudio.exe, MagicMoireStudio_with_ffmpeg.exe,
                        a .zip containing "mac" (and "arm64" / "x86_64" if both exist)
                      Checksums come from GitHub's asset digests, or a SHA256SUMS.txt asset.
  https://.../x.json  a manifest:
      {"version": "1.2.0", "notes": "...", "page": "https://...",
       "assets": {"windows": {"url": "...", "sha256": "..."},
                  "windows_ffmpeg": {...}, "mac": {...}}}

Installing in place is Windows-only (frozen exe): the new exe is downloaded,
its SHA-256 checked, the running exe renamed to .old, the new one moved in,
and the app restarted. Elsewhere the update is offered as a link.
"""
import hashlib
import json
import os
import platform
import re
import sys
import threading
import urllib.request

TIMEOUT = 15


def _ver(s):
    """Comparable version: "1.5.0-rc.2" ranks after "1.5.0-rc.1" and before "1.5.0"."""
    m = re.match(r"\D*(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\W*rc\W*(\d+))?", str(s), re.I)
    if not m:
        return (0,)
    final = m.group(4) is None
    core = tuple(int(g or 0) for g in m.groups()[:3])
    return core + ((1, 0) if final else (0, int(m.group(4))))


def variant(here, frozen):
    if sys.platform == "darwin":
        return "mac"
    if sys.platform == "win32":
        bundled = frozen and os.path.exists(os.path.join(here, "ffmpeg.exe"))
        return "windows_ffmpeg" if bundled else "windows"
    return "other"


def _get(url, user_agent):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def _pick_github_asset(assets, var):
    names = {a["name"]: a for a in assets}
    if var == "windows":
        return names.get("MagicMoireStudio.exe") or names.get("MoireStudio.exe")
    if var == "windows_ffmpeg":
        return names.get("MagicMoireStudio_with_ffmpeg.exe") or names.get("MoireStudio_with_ffmpeg.exe")
    if var == "mac":
        macs = [a for a in assets if "mac" in a["name"].lower() and a["name"].lower().endswith(".zip")]
        arch = "arm64" if platform.machine() == "arm64" else "x86_64"
        for a in macs:
            if arch in a["name"].lower() or ("intel" in a["name"].lower() and arch == "x86_64"):
                return a
        return macs[0] if macs else None
    return None


# Magic Moire Studio's own tags: v1.6.0, not magiclumensynth-v0.1.0.
TAG = re.compile(r"^v\d")


def newest_release(releases):
    """The newest Magic Moire Studio release in GitHub's release list, or None.

    What GitHub's "latest release" was while the repo held one product: published, not a
    prerelease. MagicLumenSynth's releases up to 0.1.7 are here too, so its tag must be one of ours.
    """
    ours = [r for r in releases if TAG.match(r.get("tag_name") or "")
            and not r.get("draft") and not r.get("prerelease")]
    return max(ours, key=lambda r: _ver(r["tag_name"]), default=None)


def check(source, current, var, user_agent):
    """Returns a dict describing the newest release (never raises)."""
    out = {"current": current, "available": False, "version": None, "notes": "", "page": None,
           "url": None, "sha256": None, "error": ""}
    if not source:
        out["error"] = "No update source set (Settings)."
        return out
    try:
        if source.startswith("github:"):
            repo = source.split(":", 1)[1].strip().strip("/")
            rel = newest_release(json.loads(_get(f"https://api.github.com/repos/{repo}/releases?per_page=100",
                                                 user_agent)))
            if rel is None:
                raise RuntimeError(f"no Magic Moire Studio release in {repo}")
            out.update(version=rel.get("tag_name", "").lstrip("vV"), notes=rel.get("body") or "",
                       page=rel.get("html_url"))
            asset = _pick_github_asset(rel.get("assets", []), var)
            if asset:
                out["url"] = asset["browser_download_url"]
                digest = asset.get("digest") or ""
                if digest.startswith("sha256:"):
                    out["sha256"] = digest.split(":", 1)[1]
                else:
                    sums = next((a for a in rel.get("assets", []) if a["name"].upper() == "SHA256SUMS.TXT"), None)
                    if sums:
                        for line in _get(sums["browser_download_url"], user_agent).decode().splitlines():
                            parts = line.split()
                            if len(parts) == 2 and parts[1].lstrip("*") == asset["name"]:
                                out["sha256"] = parts[0].lower()
        else:
            m = json.loads(_get(source, user_agent))
            out.update(version=str(m.get("version", "")), notes=m.get("notes", ""), page=m.get("page"))
            a = (m.get("assets") or {}).get(var) or {}
            out.update(url=a.get("url"), sha256=(a.get("sha256") or "").lower() or None)
        out["available"] = bool(out["version"]) and _ver(out["version"]) > _ver(current)
        if not out["page"]:
            out["page"] = out["url"]
    except Exception as e:
        out["error"] = f"Update check failed: {e}"
    return out


class Updater:
    def __init__(self, settings, current, here, frozen, user_agent):
        self.settings = settings
        self.current = current
        self.frozen = frozen
        self.var = variant(here, frozen)
        self.user_agent = user_agent
        self.info = {"current": current, "available": False, "error": "", "checked": False}
        self.progress = {"state": "idle", "pct": 0, "message": ""}
        self.restart_exe = None          # set when a new exe is in place
        self._lock = threading.Lock()

    @property
    def can_install(self):
        return self.frozen and sys.platform == "win32"

    def status(self):
        with self._lock:
            d = dict(self.info)
        d.update(can_install=bool(self.can_install and d.get("available") and d.get("url") and d.get("sha256")),
                 variant=self.var, progress=dict(self.progress))
        return d

    def check_async(self):
        def run():
            info = check(self.settings.data.get("update_source", ""), self.current, self.var, self.user_agent)
            info["checked"] = True
            with self._lock:
                self.info = info
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------- Windows install
    @staticmethod
    def cleanup_old():
        """Delete the previous exe left by an update (it may still be exiting)."""
        old = sys.executable + ".old"
        if not getattr(sys, "frozen", False) or not os.path.exists(old):
            return

        def run():
            import time
            for _ in range(30):
                try:
                    os.remove(old)
                    return
                except OSError:
                    time.sleep(0.5)
        threading.Thread(target=run, daemon=True).start()

    def install_async(self, on_ready):
        st = self.status()
        if not st["can_install"]:
            raise RuntimeError("This update can't be installed automatically; use the download link.")
        threading.Thread(target=self._install, args=(st["url"], st["sha256"], on_ready), daemon=True).start()

    def _install(self, url, sha, on_ready):
        exe = sys.executable
        new, old = exe + ".new", exe + ".old"
        try:
            self.progress.update(state="downloading", pct=0, message="Downloading…")
            h = hashlib.sha256()
            req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(new, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk); h.update(chunk); got += len(chunk)
                    if total:
                        self.progress.update(pct=round(100 * got / total),
                                             message=f"Downloading… {got >> 20} / {total >> 20} MB")
            if h.hexdigest().lower() != sha.lower():
                os.remove(new)
                raise RuntimeError("Download failed its checksum check; nothing was changed.")
            self.progress.update(state="installing", pct=100, message="Installing…")
            if os.path.exists(old):
                os.remove(old)
            os.rename(exe, old)          # Windows allows renaming a running exe
            try:
                os.rename(new, exe)
            except OSError:
                os.rename(old, exe)      # roll back
                raise
            self.restart_exe = exe
            self.progress.update(state="restarting", message="Restarting…")
            on_ready()
        except Exception as e:
            self.progress.update(state="error", message=str(e))
            try:
                if os.path.exists(new):
                    os.remove(new)
            except OSError:
                pass
