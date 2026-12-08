"""MagicLumenSynth's update check seam: lumensynth.updater.check against GitHub's release list.

The repo holds two products. The host's releases are tagged magiclumensynth-v* and are all
prereleases until Magic Moire Studio retires (spec #47, stories 91 and 93), so the host picks
the newest of its own tags, prereleases included, and never a Magic Moire Studio v* release.
"""
import json
import platform

from lumensynth.updater import check


def _release(tag, prerelease=False, draft=False):
    """A release as GitHub's list endpoint gives it, with the host's Windows exe and its digest."""
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": f"notes {tag}",
            "html_url": f"https://github.com/o/r/releases/tag/{tag}",
            "assets": [{"name": "MagicLumenSynth.exe", "digest": "sha256:" + "cd" * 32,
                        "browser_download_url": f"https://example.test/{tag}/MagicLumenSynth.exe"},
                       {"name": "MagicLumenSynth-mac-arm64.zip", "digest": "sha256:" + "ef" * 32,
                        "browser_download_url": f"https://example.test/{tag}/MagicLumenSynth-mac-arm64.zip"}]}


class GitHub:
    """Stands in for GitHub (check's fetch): answers the release list request with these
    releases (newest first, as GitHub sorts them), and keeps the URLs asked for."""

    def __init__(self, releases):
        self.releases, self.asked = releases, []

    def __call__(self, url, user_agent):
        self.asked.append(url)
        return json.dumps(self.releases).encode()


def test_picks_newest_host_release_including_prereleases():
    github = GitHub([
        _release("v1.7.0"),                                     # Magic Moire Studio's, newer by number
        _release("magiclumensynth-v0.3.0", prerelease=True, draft=True),
        _release("magiclumensynth-v0.2.0", prerelease=True),
        _release("v1.6.0"),
        _release("magiclumensynth-v0.1.0", prerelease=True),
    ])

    got = check("github:o/r", "0.1.0", "windows", "test", fetch=github)

    assert github.asked[0].startswith("https://api.github.com/repos/o/r/releases?")
    assert (got["error"], got["available"], got["version"]) == ("", True, "0.2.0")
    assert got["notes"] == "notes magiclumensynth-v0.2.0"
    assert got["url"] == "https://example.test/magiclumensynth-v0.2.0/MagicLumenSynth.exe"
    assert got["sha256"] == "cd" * 32


def test_mac_gets_the_zip_for_its_architecture(monkeypatch):
    monkeypatch.setattr(platform, "machine", lambda: "arm64")          # an Apple Silicon Mac

    got = check("github:o/r", "0.1.0", "mac", "test", fetch=GitHub([_release("magiclumensynth-v0.2.0", prerelease=True)]))

    assert got["url"] == "https://example.test/magiclumensynth-v0.2.0/MagicLumenSynth-mac-arm64.zip"


def test_up_to_date_when_only_magic_moire_studio_is_newer():
    github = GitHub([_release("v2.0.0"), _release("magiclumensynth-v0.2.0", prerelease=True)])

    got = check("github:o/r", "0.2.0", "windows", "test", fetch=github)

    assert (got["error"], got["available"], got["version"]) == ("", False, "0.2.0")


def test_without_a_host_release_reports_it():
    got = check("github:o/r", "0.1.0", "windows", "test", fetch=GitHub([_release("v1.6.0")]))

    assert got["available"] is False
    assert "no MagicLumenSynth release" in got["error"]
