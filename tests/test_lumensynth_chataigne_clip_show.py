"""The clip show (tools/chataigne_clip_show.py; scoobiekw/MagicLumenSynth#612): its Chataigne
project against its bundled patch, every message it sends one the patch answers; the files are
what the tool writes; the clips are small loops the Media module opens from the bundled patch's
relative paths; the LTC file decodes to 25 fps timecode from 00:00:00:00."""
import json
import os
import sys
import wave

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import chataigne_clip_show as show  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import media  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402

W, H = 32, 18


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def by_name(items, name):
    return next(i for i in items if i["niceName"] == name)


def param(node, address):
    return next(p for p in node["parameters"] if p["controlAddress"] == address)


def layers():
    return read_json(show.PROJECT)["sequences"]["items"][0]["layers"]["items"]


@pytest.fixture
def host(tmp_path):
    ctx = standalone_context(330)
    with Host((W, H), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(bundled.read(show.NAME))
        yield h
    ctx.release()


def test_the_shipped_patch_and_project_are_what_the_tool_writes():
    assert read_json(show.PATCH) == json.loads(json.dumps(show.patch()))
    assert read_json(show.PROJECT) == json.loads(json.dumps(show.project()))


def test_every_message_the_project_sends_is_one_the_patch_answers(host):
    sent = show.sent(read_json(show.PROJECT))
    assert len(sent) >= 30
    for address, args in sent:
        assert host.apply_control_message(address, args), (address, args)


def test_its_cues_take_recall_presets_and_locate_and_play_the_transport_first():
    addresses = {a for a, _ in show.sent(read_json(show.PROJECT))}
    for verb in ("/lumensynth/deck_a/take", "/lumensynth/deck_b/take", "/lumensynth/geometry/preset/recall",
                 "/lumensynth/color/preset/recall", "/lumensynth/transport/pause"):
        assert verb in addresses
    cues = by_name(layers(), "Cues")["triggers"]["items"]
    assert param(cues[0], "/time")["value"] >= 1.0       # a lead-in: a cue at 0 s could pass before LTC locks
    for cue in cues:
        first = cue["consequences"]["items"][0]["command"]
        assert first["parameters"][0]["value"] == "/lumensynth/transport/locate"
        assert first["argManager"]["items"][0]["param"]["value"] == param(cue, "/time")["value"]
    def sends(cue):
        return [(c["command"]["parameters"][0]["value"],
                 [a["param"]["value"] for a in c["command"]["argManager"]["items"]]) for c in cue["consequences"]["items"]]
    for cue in cues[:-1]:                # the whole show at its time, so the next cue after a jump puts it right
        t = param(cue, "/time")["value"]
        got = {(a, tuple(v)) for a, v in sends(cue)}
        assert sends(cue)[1] == ("/lumensynth/transport/play", [])
        assert {(f"/lumensynth/{cid}/follow", (1,)) for cid in show.CLIPS} <= got
        assert all((a, (show.at(keys, t),)) in got for _, a, _, keys in show.MAPPINGS), cue["niceName"]
    assert {(f"/lumensynth/{cid}/follow", (0,)) for cid in show.CLIPS} <= {(a, tuple(v)) for a, v in sends(cues[-1])}
    times = [param(c, "/time")["value"] for c in cues]
    assert max(b - a for a, b in zip(times, times[1:])) <= 12.0


def state(host):
    """What the show sets in the patch: the decks, the mapped parameters, Geometry's edge, the follows."""
    host.run_frame()
    values = {i["id"]: i.get("params", {}) for i in host.patch()["instances"]}
    watched = [a.split("/")[2:4] for _, a, _, _ in show.MAPPINGS] + [["geometry", "edge"]]
    watched += [[d, bus] for d in show.DECKS for bus in ("program", "preview")] + [[c, "follow"] for c in show.CLIPS]
    return {f"{i}/{p}": values[i].get(p) for i, p in watched}


def test_any_cue_on_its_own_puts_the_patch_where_the_show_is_there(host):
    """A jump of the LTC skips cues, and a patch can be left anyhow: one cue alone, on a patch left
    as the show's end left it, gives what playing from the start to it gives."""
    played = []
    for t, name, sends in show.CUES[:-1]:
        for a, args in sends:
            host.apply_control_message(a, args)
        played.append((name, state(host)))
    for a, args in show.CUES[-1][2]:
        host.apply_control_message(a, args)
    for (t, name, sends), (_, want) in zip(show.CUES[:-1], played):
        for a, args in sends:
            host.apply_control_message(a, args)
        assert state(host) == want, name
        for a, args in show.CUES[-1][2]:            # back to the end
            host.apply_control_message(a, args)


def test_every_mapping_goes_to_a_now_address_and_stays_in_its_range():
    mappings = [layer for layer in layers() if layer["type"] == "Mapping"]
    assert len(mappings) >= 8
    for layer in mappings:
        out = layer["containers"]["mapping"]["outputs"]["items"][0]["command"]
        assert out["parameters"][0]["value"].endswith("/now")
        auto = layer["containers"]["automation"]
        lo, hi = param(auto, "/range")["value"]
        assert all(lo <= param(k, "/value")["value"] <= hi for k in auto["items"]), layer["niceName"]
        assert all(0 <= param(k, "/position")["value"] <= show.LENGTH for k in auto["items"])


def test_it_chases_the_sound_cards_ltc_at_25_fps_and_waits_for_it():
    doc = read_json(show.PROJECT)
    modules = doc["modules"]["items"]
    assert {m["type"] for m in modules} == {"OSC", "Sound Card"}
    osc = by_name(modules, "LumenSynth")["params"]["containers"]
    assert param(osc["oscOutputs"]["items"][0], "/remotePort")["value"] == 9010
    ltc = by_name(modules, "Sound Card")["params"]["containers"]["ltc"]
    assert param(ltc, "/fps")["value"] == "25" == str(show.LTC_FPS)
    seq = doc["sequences"]["items"][0]
    assert param(seq, "/playAtLoad")["value"] is False   # the LTC starts it
    assert param(seq, "/ltcSyncModule")["value"] == "/soundCard" and param(seq, "/ltcSyncModule")["enabled"]
    assert param(seq, "/ltcMode")["value"] == "Receive"
    assert param(seq, "/ltcSyncTolerance")["value"] == 0.05
    assert show.LTC_LENGTH > show.LENGTH


def decode_ltc(samples, per_bit):
    """The timecodes (h, m, s, f) of the LTC in samples (biphase mark), and the bits per frame."""
    edges = np.flatnonzero(np.diff(samples.astype(int)) != 0) + 1
    runs = np.diff(np.concatenate([[0], edges, [samples.size]]))
    bits, i = [], 0
    while i < runs.size:
        if abs(runs[i] - per_bit) <= 1:
            bits.append(0)
            i += 1
        else:
            assert abs(runs[i] - per_bit / 2) <= 1 and abs(runs[i + 1] - per_bit / 2) <= 1, i
            bits.append(1)
            i += 2
    bits = np.array(bits)
    sync = np.array(show.SYNC)
    ends = [k + 16 for k in range(bits.size - 15) if (bits[k:k + 16] == sync).all()]
    codes = []
    for end in ends:
        b = bits[end - 80:end]
        val = lambda at, n: sum(int(b[at + j]) << j for j in range(n))  # noqa: E731
        assert sum(b) % 2 == 0                         # the polarity bit evens the ones
        codes.append((val(48, 4) + 10 * val(56, 2), val(32, 4) + 10 * val(40, 3),
                      val(16, 4) + 10 * val(24, 3), val(0, 4) + 10 * val(8, 2)))
    return codes


def test_the_ltc_file_is_25_fps_timecode_from_zero_covering_the_show():
    with wave.open(show.LTC_FILE, "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 1, show.LTC_RATE)
        raw = w.readframes(w.getnframes())
    samples = np.frombuffer(raw, np.uint8)
    assert np.array_equal(samples, show.ltc_samples())   # what the tool writes
    codes = decode_ltc(samples, show.LTC_RATE // (show.LTC_FPS * 80))
    assert len(codes) == show.LTC_LENGTH * show.LTC_FPS
    assert codes[0] == (0, 0, 0, 0)
    assert codes[1] == (0, 0, 0, 1) and codes[25] == (0, 0, 1, 0) and codes[60 * 25] == (0, 1, 0, 0)
    for n, (h, m, s, f) in enumerate(codes):
        assert ((h * 60 + m) * 60 + s) * 25 + f == n
    assert os.path.getsize(show.LTC_FILE) < 2_000_000


@pytest.mark.parametrize("cid", list(show.CLIPS))
def test_each_clip_is_a_small_6_second_loop_the_media_module_opens_from_the_patchs_path(cid):
    path = show.clip_path(cid)
    assert os.path.getsize(path) <= show.CLIP_BUDGET
    named = next(i for i in read_json(show.PATCH)["instances"] if i["id"] == cid)["params"]["file"]
    assert not os.path.isabs(named) and media.resolve(named) == os.path.join(media.PATCHES_DIR, named)
    m = media.open_media(named, wait=True)
    try:
        assert m.error is None, m.error
        assert m.kind == "video" and m.size == show.CLIP_SIZE
        assert m.duration == pytest.approx(show.CLIP_SECONDS, abs=0.05)
    finally:
        m.close()


def test_a_relative_path_is_found_beside_the_bundled_patches_and_an_absolute_one_is_as_given(tmp_path):
    assert os.path.samefile(media.PATCHES_DIR, bundled.PATCHES_DIR)
    assert media.resolve("nothing/here.mp4") == "nothing/here.mp4"
    there = tmp_path / "clip.mp4"
    assert media.resolve(str(there)) == str(there)
    assert media.resolve("none") == "none"


def test_the_show_runs_at_most_two_resting_effects_at_once():
    """Geometry and Colour always; the others rest at Mix 0 (Blur at Amount 0) but in their turn."""
    mapped = {"kaleidoscope": "Kaleidoscope", "twirl": "Twirl", "rgb_shift": "RGB shift", "blur": "Blur"}
    spans = {}
    for iid, name in mapped.items():
        keys = next(k for n, _, _, k in show.MAPPINGS if n == name)
        spans[iid] = (keys[0][0], keys[-1][0] if keys[-1][1] == 0 else show.LENGTH)
    for t in np.arange(0, show.LENGTH, 0.5):
        assert sum(lo < t < hi for lo, hi in spans.values()) <= 2, t
    rest = {i["id"]: i.get("params", {}) for i in read_json(show.PATCH)["instances"]}
    assert all(rest[i]["mix"] == 0.0 for i in ("kaleidoscope", "twirl", "rgb_shift")) and rest["blur"]["amount"] == 0.0


@pytest.mark.parametrize("script, sep", [("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")])
def test_both_builds_carry_the_bundled_clips_and_pictures(script, sep):
    with open(os.path.join(ROOT, script), encoding="utf-8") as f:
        text = f.read()
    for ext in sorted({p.suffix for p in (bundled.PATCHES_DIR / "media").iterdir()}):
        assert f'--add-data "patches/media/*{ext}{sep}patches/media"' in text, ext


def test_the_zoom_always_fills_the_frame_however_far_geometry_turns():
    """A turned picture's corners leave the frame unless it is zoomed in at least show.cover(turn):
    else Geometry's edge (mirror) shows as a wedge in a corner. Not during the one-frame step back."""
    keys = {n: k for n, _, _, k in show.MAPPINGS}
    for t in np.arange(0, show.LENGTH, 0.01):
        if not 63.98 < t < 64.0:
            assert show.at(keys["Zoom"], t) >= show.cover(show.at(keys["Rotate"], t)) - 1e-9, t
    assert show.cover(0) == 1 and show.cover(90) == pytest.approx(16 / 9)
