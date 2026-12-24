"""What the tests of modules that pass an input on with no pass share (a module that cuts,
test_lumensynth_cuts.py; an Effect at rest by its neutral values, test_lumensynth_neutral_rest.py):
the awkward test picture, counting passes, and a module's pass drawn where the host would pass
its input on."""
import json
import os
import shutil

import numpy as np

from lumensynth import Host
from lumensynth.manifest import MODULES_DIR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
SIZE = (16, 12)             # not square, and even: a Half size has whole pixels to halve


def drawn_copy(folder, module, drop):
    """A copy of the bundled module `module` in the modules folder `folder`, as <module>_drawn,
    without its manifest's `drop` ("rests" or "cuts"): the same pass, which the host then always
    draws, to compare with what it passes on. Returns the copy's module id."""
    name = f"{module}_drawn"
    to = os.path.join(str(folder), name)
    if not os.path.isdir(to):
        shutil.copytree(os.path.join(str(MODULES_DIR), module), to)
        path = os.path.join(to, "manifest.json")
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        assert drop in raw, f"{module} has no {drop}"
        del raw[drop]
        raw["id"] = name
        with open(path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
    return name


class Sender:
    """A sender that sends nowhere, so a Video Out puts what feeds it on air."""

    def send(self, texture):
        pass

    def release(self):
        pass


def make_host(ctx, *folders, size=SIZE):
    """A headless Host with the bundled modules, the tests' and those in `folders`."""
    return Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES, *(str(f) for f in folders)],
                senders=lambda system, name: Sender())


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


def awkward(iid, seed, **params):
    """An awkward picture source (tests/lumensynth_modules/awkward): no two pixels alike, none that
    a divide and multiply, or a colour space there and back, gives back exactly."""
    return {"id": iid, "module": "awkward", "seed": seed, "params": params}


def frame(host, dt=1 / 60):
    host.set_time(host.time + dt)
    host.run_frame()


def runs(host, iid):
    return host.status()["runs"].get(iid, 0)


def turns(host, iid):
    """The frames an instance had its turn on: its pass ran, or it held the picture it last drew."""
    status = host.status()
    return status["runs"].get(iid, 0) + status["holds"].get(iid, 0)


def same(a, b):
    """Whether two pictures are the same bit for bit (-0 as 0)."""
    return np.array_equal(np.asarray(a), np.asarray(b), equal_nan=True)
