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
