"""The suite's parts on CI's Linux machines (parts.py): together they are the whole suite."""
import pytest

from parts import in_part
from test_release_workflows import _load

FILES = {f"test_{k}.py" for k in range(11)}


def test_every_file_is_in_exactly_one_part():
    parts = [in_part(FILES, f"{k}/3") for k in (1, 2, 3)]
    assert sorted(f for p in parts for f in p) == sorted(FILES)
    assert max(map(len, parts)) - min(map(len, parts)) <= 1


@pytest.mark.parametrize("part", ["0/3", "4/3"])
def test_a_part_that_isnt_one_is_an_error_not_an_empty_run(part):
    with pytest.raises(ValueError):
        in_part(FILES, part)


@pytest.mark.parametrize("job", ["gl-linux", "compiled-linux"])
def test_the_workflow_runs_every_part(job):
    spec = _load("tests.yml")["jobs"][job]
    parts = spec["strategy"]["matrix"]["part"]
    assert spec["strategy"]["fail-fast"] is False
    step = next(s for s in spec["steps"] if s.get("name") == "Tests")
    assert step["env"]["TESTS_PART"] == "${{ matrix.part }}/%d" % len(parts) and parts == list(range(1, len(parts) + 1))


def test_the_speed_tests_run_alone_on_windows_and_not_on_linux():
    """A shared Linux machine that draws in software fails them by a slow moment (#792, #910)."""
    jobs = _load("tests.yml")["jobs"]

    def runs(job, step):
        script = next(s for s in jobs[job]["steps"] if s.get("name") == step)["run"]
        return [line.split("#")[0].split(" -m pytest ")[1].strip() for line in script.splitlines() if " -m pytest " in line]
    assert runs("test", "Test") == ['-rs -n 8 -m "not timing"', "-rs -m timing"]
    for job in ("gl-linux", "compiled-linux"):
        assert runs(job, "Tests") == ['-rs -m "not timing"'], job
