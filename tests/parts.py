"""The test suite in parts, for CI's Linux jobs, which run one test at a time on several machines
(TESTS_PART in .github/workflows/tests.yml; conftest.py)."""


def in_part(files, part):
    """The names among `files` that `part` ("2/3": the second of three) runs. A file stays whole, for
    its module fixtures; dealt out in turn by name, the parts take about as long as each other."""
    k, of = map(int, part.split("/"))
    if not 1 <= k <= of:
        raise ValueError(f"no part {part}")
    return set(sorted(files)[k - 1::of])
