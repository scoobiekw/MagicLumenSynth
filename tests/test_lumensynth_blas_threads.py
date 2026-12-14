"""numpy's BLAS runs on one thread once lumensynth is imported (scoobiekw/MagicLumenSynth#373):
the frame thread's matrix products are tiny, and OpenBLAS's worker threads make them many times
slower when the computer is busy. In a subprocess, so the environment is fresh and numpy is first
imported after lumensynth."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENV_NAMES = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")

# Asks numpy's own OpenBLAS (the scipy-openblas library its wheels bundle) how many threads it
# uses; None where numpy has another BLAS (Accelerate on a Mac), which reads no such variable.
PROBE = r"""
import ctypes, glob, json, os, sys
import lumensynth
import numpy
env = {name: os.environ.get(name) for name in %r}
here = os.path.dirname(numpy.__file__)
libs = [p for pattern in ("../numpy.libs/*openblas*", ".dylibs/*openblas*")
        for p in glob.glob(os.path.join(here, pattern))]
threads = None
for path in libs:
    lib = ctypes.CDLL(path)
    for symbol in ("scipy_openblas_get_num_threads64_", "scipy_openblas_get_num_threads", "openblas_get_num_threads"):
        get = getattr(lib, symbol, None)
        if get is not None:
            get.restype = ctypes.c_int
            threads = get()
            break
    if threads is not None:
        break
print(json.dumps({"env": env, "threads": threads, "libs": libs}))
""" % (ENV_NAMES,)


def run_probe(extra_env=None):
    env = {k: v for k, v in os.environ.items() if k not in ENV_NAMES}
    env.update(extra_env or {})
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True,
                         text=True, timeout=120, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("given", [None, ""], ids=["unset", "empty"])
def test_importing_lumensynth_caps_blas_at_one_thread(given):
    result = run_probe(None if given is None else {name: given for name in ENV_NAMES})
    assert result["env"] == {name: "1" for name in ENV_NAMES}
    if result["threads"] is None:
        pytest.skip(f"numpy has no OpenBLAS here to ask ({result['libs']})")
    assert result["threads"] == 1


def test_a_users_own_value_still_wins():
    result = run_probe({"OPENBLAS_NUM_THREADS": "2"})
    assert result["env"]["OPENBLAS_NUM_THREADS"] == "2"
    assert result["env"]["OMP_NUM_THREADS"] == "1"
    if result["threads"] is None:
        pytest.skip(f"numpy has no OpenBLAS here to ask ({result['libs']})")
    if (os.cpu_count() or 1) < 2:
        pytest.skip("OpenBLAS uses at most one thread a core")
    assert result["threads"] == 2
