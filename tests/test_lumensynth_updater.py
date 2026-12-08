"""MagicLumenSynth's update check seam: lumensynth.updater.check against GitHub's release list.

The repo holds two products. The host's releases are tagged magiclumensynth-v* and are all
prereleases until Magic Moire Studio retires (spec #47, stories 91 and 93), so the host picks
the newest of its own tags, prereleases included, and never a Magic Moire Studio v* release.
"""
import json

from lumensynth import updater
from lumensynth.updater import check


def _release(tag, prerelease=False, draft=False):
    """A release as GitHub's list endpoint gives it, with the host's Windows exe and its digest."""
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": f"notes {tag}",
            "html_url": f"https://github.com/o/r/releases/tag/{tag}",
            "assets": [{"name": "MagicLumenSynth.exe", "digest": "sha256:" + "cd" * 32,
                        "browser_download_url": f"https://example.test/{tag}/MagicLumenSynth.exe"},
                       {"name": "MagicLumenSynth-mac-arm64.zip", "digest": "sha256:" + "ef" * 32,
                        "browser_download_url": f"https://example.test/{tag}/MagicLumenSynth-mac-arm64.zip"}]}


def _github(monkeypatch, releases):
    """Answer the release list request with these releases (newest first, as GitHub sorts them)."""
    asked = []

    def get(url, user_agent):
        asked.append(url)
        return json.dumps(releases).encode()
    monkeypatch.setattr(updater, "_get", get)
    return asked


def test_picks_newest_host_release_including_prereleases(monkeypatch):
    asked = _github(monkeypatch, [
        _release("v1.7.0"),                                     # Magic Moire Studio's, newer by number
        _release("magiclumensynth-v0.3.0", prerelease=True, draft=True),
        _release("magiclumensynth-v0.2.0", prerelease=True),
        _release("v1.6.0"),
        _release("magiclumensynth-v0.1.0", prerelease=True),
    ])

    got = check("github:o/r", "0.1.0", "windows", "test")

    assert asked[0].startswith("https://api.github.com/repos/o/r/releases?")
    assert (got["error"], got["available"], got["version"]) == ("", True, "0.2.0")
    assert got["notes"] == "notes magiclumensynth-v0.2.0"
    assert got["url"] == "https://example.test/magiclumensynth-v0.2.0/MagicLumenSynth.exe"
    assert got["sha256"] == "cd" * 32


def test_mac_gets_the_zip_for_its_architecture(monkeypatch):
    _github(monkeypatch, [_release("magiclumensynth-v0.2.0", prerelease=True)])
    monkeypatch.setattr(updater.platform, "machine", lambda: "arm64")

    got = check("github:o/r", "0.1.0", "mac", "test")

    assert got["url"] == "https://example.test/magiclumensynth-v0.2.0/MagicLumenSynth-mac-arm64.zip"


def test_up_to_date_when_only_magic_moire_studio_is_newer(monkeypatch):
    _github(monkeypatch, [_release("v2.0.0"), _release("magiclumensynth-v0.2.0", prerelease=True)])

    got = check("github:o/r", "0.2.0", "windows", "test")

    assert (got["error"], got["available"], got["version"]) == ("", False, "0.2.0")


def test_without_a_host_release_reports_it(monkeypatch):
    _github(monkeypatch, [_release("v1.6.0")])

    got = check("github:o/r", "0.1.0", "windows", "test")

    assert got["available"] is False
    assert "no MagicLumenSynth release" in got["error"]
