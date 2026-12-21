"""A warm Swap within a frame (scoobiekw/MagicLumenSynth#735): the textures and framebuffers a
live edit's graph draws into come from the Host's pool (gl_pool.py), filled by the graphs edits
replaced; a live edit from another thread is built and warmed up at the end of the frame after it
arrives and lands at the start of the next one; and Host.precompile compiles the Group library's
programs at launch, so the first Swap to a chain compiles nothing.

The tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe)."""
import os
import sys
import tempfile
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

W, H = 96, 64
CHAINS = [["feedback", "twirl"], ["kaleidoscope", "rgb_shift"], ["edges", "blur"]]


class Sender:
    def send(self, texture):
        pass

    def release(self):
        pass


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def wire(a, b):
    return {"from": a, "to": b}


def chain_patch(mods, prefix, gid="fx", name="FX"):
    """send -> [Group gid: mods, in a row] -> out."""
    ids = [f"{prefix}_{m}" for m in mods]
    patch = {"format": 5,
             "instances": [{"id": "send", "module": "pattern"}] + [{"id": i, "module": m} for i, m in zip(ids, mods)]
             + [{"id": "out", "module": "video_out"}],
             "wires": [wire([a, "picture"], [b, "picture"]) for a, b in zip(ids, ids[1:])]
             + [wire(["send", "picture"], [ids[0], "picture"]), wire([ids[-1], "picture"], ["out", "picture"])]}
    return edits.apply(patch, [{"op": "group", "ids": ids, "id": gid, "name": name}])


@pytest.fixture
def host(ctx):
    with tempfile.TemporaryDirectory() as folder:
        with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR], folder=folder,
                  senders=lambda system, name: Sender()) as h:
            for n, mods in enumerate(CHAINS):
                doc = group_library.from_patch(chain_patch(mods, f"L{n}", "g", f"Chain {n}"), "g", f"Chain {n}")
                h.group_library.save(f"Chain {n}", doc, replace=True)
            h.load_patch(chain_patch(CHAINS[0], "c0"))
            h.set_time(0.0)
            h.run_frame()
            yield h


def frame(h):
    h.set_time(h.time + 1 / 60)
    h.run_frame()


def modules(h):
    return sorted(i["module"] for i in h.patch()["instances"])


# ---------------------------------------------------------------------------- the pool
def test_a_warm_swap_makes_no_new_textures_or_framebuffers(host):
    for n in (1, 2, 0, 1, 2, 0):                # every chain's shapes made once, then given back
        host.swap_group("fx", f"Chain {n}")
        frame(host)
    made = host.pool.made
    for n in (1, 2, 0):
        host.swap_group("fx", f"Chain {n}")
        frame(host)
        assert modules(host) == sorted(["pattern", "video_out", *CHAINS[n]])
    assert host.pool.made == made


# ---------------------------------------------------------------------------- staged swaps
def from_another_thread(fn):
    t = threading.Thread(target=fn)
    t.start()
    t.join()


def test_a_swap_from_another_thread_is_built_after_one_frame_and_lands_on_the_next(host):
    from_another_thread(lambda: host.swap_group("fx", "Chain 1"))
    made = host.pool.made
    frame(host)                                 # the frame runs the patch as it was, then builds the edit's graph
    assert modules(host) == sorted(["pattern", "video_out", *CHAINS[0]])
    assert host.pool.made > made                # (a first swap: its textures are new)
    made, graph = host.pool.made, host.graph
    frame(host)                                 # it lands: nothing built on this frame
    assert modules(host) == sorted(["pattern", "video_out", *CHAINS[1]])
    assert host.graph is not graph and host.pool.made == made
    assert host.history()["undo"] is not None


def test_edits_behind_a_staged_swap_keep_their_order(host):
    def osc():
        host.swap_group("fx", "Chain 1")
        host.apply_edits([{"op": "rename", "id": "send", "name": "Source"}])     # (in place: waits its turn)
        host.add_instance({"id": "more", "module": "pattern"})
    from_another_thread(osc)
    frame(host)
    assert modules(host) == sorted(["pattern", "video_out", *CHAINS[0]])     # all wait for the swap
    for _ in range(3):
        frame(host)
    assert modules(host) == sorted(["pattern", "pattern", "video_out", *CHAINS[1]])
    assert {i["id"]: i.get("name") for i in host.patch()["instances"]}["send"] == "Source"


def test_a_staged_graph_the_patch_moved_away_from_is_given_up(host):
    from_another_thread(lambda: host.swap_group("fx", "Chain 1"))
    frame(host)                                 # built against Chain 0's patch...
    host.swap_group("fx", "Chain 2")            # ...which an edit on this thread changes first
    graph = host.graph
    frame(host)                                 # so it is checked again, and no longer applies
    assert host.graph is graph
    assert modules(host) == sorted(["pattern", "video_out", *CHAINS[2]])
    assert not host.status()["errors"]


# ---------------------------------------------------------------------------- precompiling
def test_after_precompile_the_first_swap_to_each_library_group_compiles_nothing_and_makes_no_textures(host):
    host.precompile()
    compiled, made = host.programs.compiled, host.pool.made
    for n in (1, 2):
        host.swap_group("fx", f"Chain {n}")
        frame(host)
        assert modules(host) == sorted(["pattern", "video_out", *CHAINS[n]])
    assert host.programs.compiled == compiled
    assert host.pool.made - made <= 1           # (but a pass drawing two outputs: its framebuffer, once)


def test_a_group_saved_to_the_library_is_compiled_with_the_next_frame(host):
    host.precompile()
    patch = chain_patch(["drop_shadow", "luma_key"], "new", "g", "Fresh")
    host.group_library.save("Fresh", group_library.from_patch(patch, "g", "Fresh"))
    frame(host)
    compiled = host.programs.compiled
    host.swap_group("fx", "Fresh")
    assert modules(host) == sorted(["pattern", "video_out", "drop_shadow", "luma_key"])
    assert host.programs.compiled == compiled


def test_precompiled_programs_outlast_the_edits_that_age_spares(host):
    host.precompile()
    for _ in range(8):                          # more than programs.KEEP edits
        host.apply_edits([{"op": "add_instance", "instance": {"id": "x", "module": "solid"}}])
        host.apply_edits([{"op": "remove_instance", "id": "x"}])
    compiled = host.programs.compiled
    host.swap_group("fx", "Chain 2")
    assert host.programs.compiled == compiled


def test_a_staged_graph_for_a_patch_since_replaced_is_released(host):
    from_another_thread(lambda: host.swap_group("fx", "Chain 1"))
    frame(host)                                 # staged against this patch
    host.load_patch(chain_patch(CHAINS[2], "c2"))
    spares = len(host.pool)
    frame(host)                                 # its edits no longer apply; its graph is given back
    assert len(host.pool) > spares
    assert modules(host) == sorted(["pattern", "video_out", *CHAINS[2]])


def test_a_swap_osc_sends_is_staged_too(host):
    """OSC's batches run on the frame thread at a frame's start (Host.at_next_frame), so a swap
    they send would land whole on that frame: it is staged as one from another thread is."""
    frames, ran_in, after = [0], [], []

    def batch():
        ran_in.append(frames[0])                # the frame running it
        return host.apply_control_message("/lumensynth/fx/swap", ["Chain 1"])
    answers = []
    t = threading.Thread(target=lambda: answers.append(host.at_next_frame(batch)))
    t.start()
    while t.is_alive() or len(after) < (ran_in[0] if ran_in else 0) + 2:
        frames[0] += 1
        frame(host)
        after.append(modules(host))             # as frame n left it: after[n - 1]
    t.join()
    assert answers == [True]
    n = ran_in[0]
    assert after[n - 1] == sorted(["pattern", "video_out", *CHAINS[0]])     # not on the frame that ran it
    assert after[n] == sorted(["pattern", "video_out", *CHAINS[1]])         # it lands on the next
