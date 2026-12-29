"""Uploading test builds to the website (tools/publish_test_build.py), against a pretend server."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import publish_test_build as ptb  # noqa: E402

REMOTE = "/web/htdocs/unclemagic/lumensynth"
AT = REMOTE + "/test-builds/claude-mapping-ux"
NEW = "abc1234"


class Server:
    """SFTP as far as the upload uses it: files by path, folders that exist."""

    def __init__(self, *files):
        self.files = {f: b"" for f in files}
        self.folders = {"/", "/web", "/web/htdocs", "/web/htdocs/unclemagic", REMOTE}

    def stat(self, path):
        if path in self.folders:
            return os.stat(ROOT)
        raise FileNotFoundError(path)

    def mkdir(self, path):
        self.folders.add(path)

    def put(self, local, to):
        with open(local, "rb") as f:
            self.files[to] = f.read()

    def posix_rename(self, old, new):
        self.files[new] = self.files.pop(old)

    def listdir(self, folder):
        return [f.rsplit("/", 1)[1] for f in self.files if f.rsplit("/", 1)[0] == folder]

    def remove(self, path):
        del self.files[path]


def built(tmp_path, *kinds, commit=NEW):
    for kind in kinds:
        folder = tmp_path / kind.replace(".", "-")
        folder.mkdir()
        (folder / kind).write_bytes(b"new build")
        (folder / "commit.txt").write_text(commit + "\n", encoding="utf-8")
    return ptb.builds(str(tmp_path))


def test_the_files_carry_their_commit_and_replace_older_builds_of_their_kind_only(tmp_path):
    keep = [AT + "/MagicLumenSynth-mac-arm64-1111111.zip", AT + "/notes.txt", AT + "/MagicLumenSynth.exe",
            REMOTE + "/test-builds/main/MagicLumenSynth-2222222.exe", REMOTE + "/index.html"]
    server = Server(AT + "/MagicLumenSynth-1111111.exe", AT + "/MagicLumenSynth-3333333.exe.part", *keep)
    found = built(tmp_path, "MagicLumenSynth.exe")
    assert ptb.upload(server, found, REMOTE, "claude/mapping-ux") == ["MagicLumenSynth-abc1234.exe"]
    assert sorted(server.files) == sorted([*keep, AT + "/MagicLumenSynth-abc1234.exe"])
    assert server.files[AT + "/MagicLumenSynth-abc1234.exe"] == b"new build"
    assert AT in server.folders


def test_a_dry_run_changes_nothing(tmp_path):
    server = Server(AT + "/MagicLumenSynth-1111111.exe")
    before = dict(server.files), set(server.folders)
    ptb.upload(server, built(tmp_path, "MagicLumenSynth.exe"), REMOTE, "claude/mapping-ux", dry_run=True)
    assert (server.files, server.folders) == before


@pytest.mark.parametrize("name", ["..", "../..", "/etc", "a/../../b", ""])
def test_a_branch_name_cant_climb_out_of_the_test_builds_folder(name):
    folder = ptb.slug(name)
    assert folder and "/" not in folder and folder not in (".", "..")


def test_a_build_without_its_commit_is_refused(tmp_path):
    (tmp_path / "MagicLumenSynth.exe").write_bytes(b"x")
    with pytest.raises(SystemExit, match="commit.txt"):
        ptb.builds(str(tmp_path))


class Answer:
    def __init__(self, length):
        self.headers = {"Content-Length": length} if length else {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_a_link_the_site_doesnt_serve_whole_is_reported():
    link = ptb.url("main", "MagicLumenSynth-abc1234.exe")
    assert link == ("https://kennedy-williams.net/unclemagic/lumensynth/test-builds/main/"
                    "MagicLumenSynth-abc1234.exe")
    assert ptb.served(link, 9, lambda *a, **k: Answer("9")) == ""
    assert ptb.served(link, 9, lambda *a, **k: Answer(None)) == ""
    assert "4 bytes" in ptb.served(link, 9, lambda *a, **k: Answer("4"))

    def down(*_, **__):
        raise OSError("503")
    assert "503" in ptb.served(link, 9, down)
