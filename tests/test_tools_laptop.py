"""tools/laptop.py and tools/laptop_job.ps1: a commit tried on the show laptop from the other PC."""
import os
import subprocess
import sys

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import laptop  # noqa: E402

JOB = os.path.join(ROOT, "tools", "laptop_job.ps1")
windows = pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")


def workflow(name):
    with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_only_a_push_to_a_laptop_branch_reaches_the_laptop():
    """A pull request, which anyone can open, never runs on it, nor do the repo's own tests."""
    ours = workflow("laptop.yml")
    assert ours[True] == {"push": {"branches": ["laptop/**"]}}          # YAML reads "on" as True
    assert ours["jobs"]["laptop"]["runs-on"] == ["self-hosted", "Windows", laptop.LABEL]
    assert laptop.LABEL not in str(workflow("tests.yml"))


@windows
def test_what_the_laptop_packs_only_the_key_opens(tmp_path):
    key, cert, other, other_cert = (str(tmp_path / n) for n in ("key.pem", "cert.pem", "other.pem", "other-cert.pem"))
    laptop.new_key(key, cert)
    laptop.new_key(other, other_cert)
    results = tmp_path / "results"
    (results / "test").mkdir(parents=True)
    (results / "test" / "played itself.txt").write_text("3600 frames, none late", encoding="utf-8")
    sealed = str(tmp_path / "results.bin")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", JOB, "-Pack", str(results), "-Cert", cert,
                    "-Results", sealed], check=True, capture_output=True)
    with open(sealed, "rb") as f:
        assert b"played itself" not in f.read()
    laptop.decrypt(sealed, key, cert, str(tmp_path / "opened"))
    assert (tmp_path / "opened" / "test" / "played itself.txt").read_text(encoding="utf-8") == "3600 frames, none late"
    with pytest.raises(subprocess.CalledProcessError):
        laptop.decrypt(sealed, other, other_cert, str(tmp_path / "not"))


@windows
def test_a_laptop_in_use_is_left_alone(tmp_path):
    """Nobody can have been away for a million minutes: it gives up, touches nothing and says why."""
    builds = tmp_path / "builds"
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", JOB, "-Exe", sys.executable, "-Play",
                           "-Idle", "1000000", "-Wait", "0", "-Builds", str(builds), "-Results", str(tmp_path / "r.bin")],
                          capture_output=True, text=True)
    assert done.returncode == 3 and done.stdout.startswith("Not tried: ")
    assert not builds.exists() and not (tmp_path / "r.bin").exists()


def test_a_laptop_that_is_away_ends_the_run(monkeypatch):
    """Nothing stays queued to start by itself when the laptop next comes on, at a show."""
    asked, clock = [], iter(range(0, 100000, 400))

    def gh(path, *more):
        asked.append((path, *more))
        if path.startswith("actions/runs?"):
            return {"workflow_runs": [{"id": 7}]}
        if path.endswith("/jobs"):
            return {"jobs": [{"name": "On the show laptop", "status": "queued", "conclusion": None}]}
        return {"status": "queued", "conclusion": None}
    monkeypatch.setattr(laptop, "gh", gh)
    monkeypatch.setattr(laptop.time, "sleep", lambda s: None)
    monkeypatch.setattr(laptop.time, "monotonic", lambda: next(clock))
    assert laptop.follow("laptop/play-1", away=30) == (7, "the laptop didn't take it")
    assert ("actions/runs/7/cancel", "-X", "POST") in asked


@windows
def test_one_session_at_a_time_has_the_laptop(tmp_path, monkeypatch, capsys):
    """GitHub keeps one run waiting and drops the others, so the next isn't sent before the last is done."""
    lock, first = str(tmp_path / "link" / "turn.lock"), None

    def sleep(seconds):
        nonlocal first
        assert first is not None, "it waited for nobody"
        first.__exit__(None, None, None)            # the other session's run is done
        first = None
    monkeypatch.setattr(laptop.time, "sleep", sleep)
    with laptop.turn(lock):
        pass
    first = laptop.turn(lock)
    first.__enter__()
    with laptop.turn(lock):
        assert first is None
    assert capsys.readouterr().out.count("another session has the laptop") == 1


def test_nothing_is_sent_until_the_laptop_is_there(monkeypatch):
    seen = iter([None, {"status": "offline"}, {"status": "online"}])
    monkeypatch.setattr(laptop, "laptop", lambda: next(seen))
    monkeypatch.setattr(laptop.time, "sleep", lambda s: None)
    assert laptop.come(1.0)
    monkeypatch.setattr(laptop, "laptop", lambda: {"status": "offline"})
    assert not laptop.come(0.0)


@windows
@pytest.mark.parametrize("code, ended", [(0, 0), (3, 1)])
def test_a_branchs_own_script_runs_with_a_folder_and_the_patch(tmp_path, code, ended):
    root, work, out, here = (tmp_path / n for n in ("code", "work", "out", "computer"))
    for folder in (root / "tools", root / "requirements", here):
        folder.mkdir(parents=True)
    (root / "requirements" / "app-windows.txt").write_text("", encoding="utf-8")
    (root / "tools" / "on_laptop.py").write_text(
        "import os, sys\nout, patch = sys.argv[1:]\nprint('the patch is', os.path.basename(patch))\n"
        f"open(os.path.join(out, 'figures.txt'), 'w').write('1.5 ms')\nsys.exit({code})\n", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "venv", str(work / "python")], check=True)
    script = os.path.join(ROOT, "tools", "laptop_test.ps1")
    # no clipboard: a failure is put on it for whoever sits there
    command = f"function Set-Clipboard {{ }}; & '{script}' -Only 8 -NoAsk -Root '{root}' -Work '{work}' -Out '{out}' -Settings '{here}'; exit $LASTEXITCODE"
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], capture_output=True, text=True,
                          env={**os.environ, "LOCALAPPDATA": str(here)})
    assert done.returncode == ended, done.stdout + done.stderr
    assert (out / "script" / "figures.txt").read_text() == "1.5 ms"
    assert "the patch is last_patch.json" in done.stdout


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8", "utf-8-sig"])
def test_the_results_are_read_as_either_side_writes_them(tmp_path, encoding):
    (tmp_path / "script.txt").write_bytes("60 fps: 0 late, 86 °C\r\nmoving\r\n".encode(encoding))
    assert laptop.text_of(tmp_path / "script.txt") == "60 fps: 0 late, 86 °C\nmoving\n"
