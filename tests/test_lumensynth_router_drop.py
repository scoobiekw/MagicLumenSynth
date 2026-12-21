"""A drop onto a Router (scoobiekw/MagicLumenSynth#717): a wire, or a Group from the Group library,
dropped onto a Router's wired input, or onto the Router's box, wires its lowest free input, so it
adds an input and keeps the others; held with Shift, a drop on a wired input replaces what it
had, as a drop on any other module's input does.

The page's own routerTarget runs here under Node (skipped where there is none)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import page_source  # noqa: E402


def router_target_source():
    text = page_source.page_text()
    start = text.index("function routerTarget(")
    return text[start:text.index("\n}\n", start) + 3]


def target(box, wired, port, replace=False):
    """Where a drop onto `port` of `box` (None: its body) wires, with these of its inputs wired."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    wires = [{"from": ["src", "picture"], "to": [box["id"], p]} for p in wired]
    script = (f"{router_target_source()}\nconsole.log(JSON.stringify(routerTarget("
              f"{json.dumps(box)}, {json.dumps(wires)}, {json.dumps(port)}, {json.dumps(replace)})));")
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def router(n, module="router"):
    return {"id": "r1", "module": module, "router": True,
            "inputs": [{"id": f"input{i}", "kind": "picture"} for i in range(1, n + 1)]}


MIXER = {"id": "mix1", "module": "mixer", "inputs": [{"id": "a"}, {"id": "b"}]}


@pytest.mark.parametrize("module", ["router", "matrix"])
def test_a_drop_on_a_routers_wired_input_wires_its_spare(module):
    assert target(router(3, module), ["input1", "input2"], "input1") == "input3"


def test_a_drop_fills_the_lowest_free_input_before_the_spare():
    assert target(router(4), ["input1", "input3"], "input3") == "input2"
    assert target(router(5), ["input1", "input4"], "input1") == "input2"


def test_a_drop_on_the_routers_box_fills_its_lowest_free_input():
    assert target(router(3), ["input1", "input2"], None) == "input3"
    assert target(router(3), ["input2"], None) == "input1"


def test_a_drop_on_a_free_input_wires_that_input():
    assert target(router(4), ["input1", "input3"], "input4") == "input4"


def test_shift_replaces_what_a_routers_wired_input_had():
    assert target(router(3), ["input1", "input2"], "input1", replace=True) == "input1"


def test_shift_on_the_routers_box_still_fills_a_free_input():
    assert target(router(3), ["input1", "input2"], None, replace=True) == "input3"


def test_any_other_modules_input_is_replaced_as_before():
    assert target(MIXER, ["a"], "a") == "a"
    assert target(MIXER, ["a"], None) is None
