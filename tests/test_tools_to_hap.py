"""tools/to_hap.ps1, which converts a folder of clips to HAP: every frame once, with its color and
transparency as the app's own reader (lumensynth/media.py) shows them, and the originals untouched."""
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import media  # noqa: E402

SCRIPT = os.path.join(ROOT, "tools", "to_hap.ps1")
POWERSHELL = shutil.which("powershell")

pytest.importorskip("av")
pytestmark = pytest.mark.skipif(not (POWERSHELL and shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                reason="to_hap.ps1 runs on Windows, with ffmpeg on the PATH")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *args], check=True, timeout=60)


def convert(folder, *args):
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT,
                           str(folder), *args], capture_output=True, text=True, timeout=100, stdin=subprocess.DEVNULL)


def opened(path):
    m = media.open_media(str(path), wait=True)
    assert m.error is None, m.error
    return m


def color(c, size, alpha=""):
    return f"color=c={c}{alpha}:s={size}:r=25:d=0.4,format=rgba"


def test_a_folder_of_clips_becomes_hap_with_every_frame_its_color_and_its_transparency(tmp_path):
    clear, hd, odd = tmp_path / "clear [1] & 50%.mov", tmp_path / "clip.mp4", tmp_path / "clip.mkv"
    ffmpeg("-f", "lavfi", "-i", color("0xC83219", "64x48", "@0.5"), "-c:v", "qtrle", str(clear))
    ffmpeg("-f", "lavfi", "-i", color("0xC83219", "1280x720"), "-vf", "scale=out_color_matrix=bt709",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-qp", "4", str(hd))          # HD that doesn't name its matrix
    ffmpeg("-f", "lavfi", "-i", color("0xC83219", "62x46"), "-f", "lavfi", "-i", "sine=d=0.4",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(odd))
    (tmp_path / "broken.mov").write_text("not a video")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    done = convert(tmp_path)
    assert done.returncode == 1 and "3 converted" in done.stdout and "failed: broken.mov" in done.stdout, done.stdout + done.stderr
    out = tmp_path / "HAP"
    assert sorted(p.name for p in out.iterdir()) == ["clear [1] & 50%.mov", "clip_mkv.mov", "clip_mp4.mov", "to_hap.log"]
    assert "broken.mov" in (out / "to_hap.log").read_text(encoding="utf-8-sig")        # only what failed
    assert "clip.mp4" not in (out / "to_hap.log").read_text(encoding="utf-8-sig")
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before
    for name, size, alpha in ((clear.name, (64, 48), 128), ("clip_mp4.mov", (1280, 720), 255), ("clip_mkv.mov", (64, 48), 255)):
        m = opened(out / name)
        assert (m.codec, m.frames, m.size, m.intra) == ("HAP", 10, size, True), name
        assert m.duration == pytest.approx(0.4, abs=0.01)
        assert [int(v) for v in m.frame(5)[20, 20]] == [pytest.approx(v, abs=6) for v in (200, 50, 25, alpha)], name
        m.close()

    (tmp_path / "broken.mov").unlink()
    again = convert(tmp_path)
    assert again.returncode == 0 and "0 converted" in again.stdout and "3 skipped" in again.stdout, again.stdout + again.stderr


def test_a_clip_filmed_upright_stays_upright(tmp_path):
    flat = tmp_path / "flat.mp4"
    ffmpeg("-f", "lavfi", "-i", color("0xC83219", "64x32"), "-vf", "drawbox=w=32:c=0x1932C8:t=fill",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-qp", "4", str(flat))
    ffmpeg("-display_rotation", "90", "-i", str(flat), "-c", "copy", str(tmp_path / "phone.mp4"))     # as a phone writes it
    flat.unlink()
    done = convert(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    m = opened(tmp_path / "HAP" / "phone.mov")
    top, bottom = (m.frame(5)[y, 16].astype(int) for y in (8, 56))
    assert m.size == (32, 64) and abs(top - bottom).max() > 100         # its two halves one above the other
    m.close()


def test_a_whole_drive_is_its_top_folder_wherever_powershell_is(tmp_path):
    drive = next((d for d in "QRTUVWXYZ" if not os.path.exists(f"{d}:\\")), None)
    if drive is None:
        pytest.skip("no free drive letter")
    (tmp_path / "sub").mkdir()
    for name in ("top.mp4", "sub/inner.mp4"):
        ffmpeg("-f", "lavfi", "-i", color("0xC83219", "64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / name))
    subprocess.run(["subst", f"{drive}:", str(tmp_path)], check=True)
    try:
        done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, f"{drive}:\\"],
                              capture_output=True, text=True, timeout=100, stdin=subprocess.DEVNULL, cwd=f"{drive}:\\sub")
    finally:
        subprocess.run(["subst", f"{drive}:", "/D"], check=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert [p.name for p in (tmp_path / "HAP").rglob("*.mov")] == ["top.mov"]


def test_what_ffmpeg_said_about_a_clip_it_couldnt_write_is_in_the_log(tmp_path):
    ffmpeg("-f", "lavfi", "-i", color("0xC83219", "64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / "it's 50%.mp4"))
    (tmp_path / "HAP" / "it's 50%.part").mkdir(parents=True)          # a folder in its way
    done = convert(tmp_path)
    assert done.returncode == 1 and "1 failed" in done.stdout, done.stdout + done.stderr
    log = (tmp_path / "HAP" / "to_hap.log").read_text(encoding="utf-8-sig")
    assert "ffmpeg version" in log and "-c:v hap" in log and "it's 50%.part: " in log


def test_a_folder_that_isnt_there_says_so(tmp_path):
    done = convert(tmp_path / "gone")
    assert done.returncode != 0 and "No such folder" in done.stderr
