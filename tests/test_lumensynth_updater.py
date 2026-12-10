"""MagicLumenSynth's update check seam: lumensynth.updater.check against GitHub's release list,
and Updater, which the app runs it through at launch.

The releases are tagged magiclumensynth-v* (the old repo also holds Magic Moire Studio's v*
releases, never offered). Below 1.0 the test builds (GitHub prereleases) are offered too; from
1.0 on only official releases are. A draft is never offered. No test asks the network: GitHub
is a stand-in.
"""
import json
import platform
import threading

import pytest

from lumensynth import menu
from lumensynth.updater import Updater, check, offers_test_builds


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


@pytest.mark.parametrize("current, offered", [
    ("0.2.1", True), ("0.9.9", True), ("0.10.0", True),
    ("1.0.0-rc.1", True),                       # a 1.0 release candidate is still below 1.0
    ("1.0.0", False), ("1.0.1", False), ("1.2.0-rc.1", False), ("2.0.0", False),
])
def test_test_builds_are_offered_only_below_1_0(current, offered):
    assert offers_test_builds(current) is offered


def test_below_1_0_a_newer_test_build_is_offered_and_says_so():
    github = GitHub([_release("magiclumensynth-v0.3.0", prerelease=True),
                     _release("magiclumensynth-v0.2.1")])

    got = check("github:o/r", "0.2.1", "windows", "test", fetch=github)

    assert (got["error"], got["available"], got["version"], got["test_build"]) == ("", True, "0.3.0", True)


def test_from_1_0_test_builds_are_passed_over_for_the_newest_official_release():
    github = GitHub([_release("magiclumensynth-v1.2.0-rc.1", prerelease=True),
                     _release("magiclumensynth-v1.1.0"),
                     _release("magiclumensynth-v1.0.0")])

    got = check("github:o/r", "1.0.0", "windows", "test", fetch=github)

    assert (got["error"], got["available"], got["version"], got["test_build"]) == ("", True, "1.1.0", False)


def test_from_1_0_only_a_newer_test_build_is_not_an_update():
    github = GitHub([_release("magiclumensynth-v1.1.0-rc.1", prerelease=True),
                     _release("magiclumensynth-v1.0.0")])

    got = check("github:o/r", "1.0.0", "windows", "test", fetch=github)

    assert (got["error"], got["available"], got["version"]) == ("", False, "1.0.0")


@pytest.mark.parametrize("current", ["0.2.1", "1.0.0"])
def test_a_draft_is_never_offered(current):
    github = GitHub([_release("magiclumensynth-v9.0.0", draft=True),
                     _release("magiclumensynth-v8.0.0", prerelease=True, draft=True),
                     _release(f"magiclumensynth-v{current}")])

    got = check("github:o/r", current, "windows", "test", fetch=github)

    assert (got["available"], got["version"]) == (False, current)


class SlowGitHub:
    """Stands in for check: holds each check until `go` is set, so a test can see the app doesn't
    wait for it."""

    def __init__(self, found):
        self.found, self.go, self.calls = found, threading.Event(), []

    def __call__(self, current):
        self.calls.append(current)
        self.go.wait(5)
        return {"current": current, "available": True, "version": "0.3.0", "page": "https://example.test/rel",
                "url": None, "test_build": True, "error": "", **self.found}


def wait_checked(updater):
    for _ in range(500):
        if updater.status()["checked"]:
            return updater.status()
        threading.Event().wait(0.01)
    raise AssertionError("the check never finished")


def test_the_check_runs_without_holding_up_the_app(tmp_path):
    github = SlowGitHub({})
    updater = Updater(tmp_path, "0.2.1", check=github)

    updater.check_async()                       # returns while GitHub hasn't answered
    during = updater.status()
    updater.check_async()                       # one check at a time
    github.go.set()
    after = wait_checked(updater)

    assert (during["checked"], during["checking"], during["available"]) == (False, True, False)
    assert updater.page() is not None and after["available"] and not after["checking"]
    assert (after["version"], after["test_build"]) == ("0.3.0", True)
    assert github.calls == ["0.2.1"]


def test_no_release_page_is_offered_without_a_newer_release(tmp_path):
    github = SlowGitHub({"available": False})
    github.go.set()
    updater = Updater(tmp_path, "0.3.0", check=github)

    updater.check_async()

    assert wait_checked(updater)["available"] is False
    assert updater.page() is None


def test_checking_at_start_is_on_until_turned_off_and_is_kept_in_the_settings_folder(tmp_path):
    assert Updater(tmp_path).check_on_start is True

    Updater(tmp_path).set_check_on_start(False)

    assert Updater(tmp_path).check_on_start is False            # the next start reads it
    assert Updater(tmp_path).status()["check_on_start"] is False
    assert (tmp_path / "updates.json").exists()
    Updater(tmp_path).set_check_on_start(True)
    assert Updater(tmp_path).check_on_start is True


def test_a_damaged_settings_file_leaves_the_check_on(tmp_path):
    (tmp_path / "updates.json").write_text("not json", encoding="utf-8")

    assert Updater(tmp_path).check_on_start is True


@pytest.mark.parametrize("on", [True, False])
def test_the_help_menu_offers_a_check_and_shows_whether_it_checks_at_start(on):
    help_menu = next(m for m in menu.build("main", {"check_updates_on_start": on})["menus"] if m["id"] == "help")
    items = {i.get("action"): i for i in help_menu["items"] if "action" in i}

    assert "check_updates" in items
    toggle = items["check_updates_on_start"]
    assert (toggle["checked"], toggle["args"]) == (on, {"on": not on})
