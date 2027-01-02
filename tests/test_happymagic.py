"""HappyMagic (happymagic/), the window that converts clips to HAP: what it finds in what is dropped, every
copy with its picture and transparency as the app's own reader shows them, and the originals untouched."""
import ctypes
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from happymagic import convert  # noqa: E402
from happymagic import window  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(bool(convert.refusal(FFMPEG)), reason="needs an ffmpeg that writes HAP on the PATH")


def ffmpeg(*args):
    subprocess.run([FFMPEG, "-nostdin", "-v", "error", *map(str, args)], check=True, timeout=60)


def color(size, alpha="", seconds=0.4):
    return "-f", "lavfi", "-i", f"color=c=0xC83219{alpha}:s={size}:r=25:d={seconds},format=rgba"


def made(clip, out=None, **kept):
    return convert.Converter(FFMPEG).convert(clip if isinstance(clip, convert.Clip) else convert.Clip(str(clip)), out, **kept)


def touch(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def shown(found):
    return [c.shown.replace("\\", "/") for c in found[0]]


# ------------------------------------------------------------ what is found
def test_a_dropped_folder_gives_its_videos_and_leaves_the_rest(tmp_path):
    for name in ("b.MOV", "a.mp4", "notes.txt", "cover.jpg", "._a.mp4", "deep/c.webm", "deep/er/d.mkv", "deep/HAP/e.mov", "HAP/a.mov"):
        touch(tmp_path / name)
    assert shown(convert.find([tmp_path])) == ["a.mp4", "b.MOV", "deep/c.webm", "deep/er/d.mkv", "deep/HAP/e.mov"]    # not its own copies
    assert convert.find([tmp_path])[1] == 3
    flat = convert.find([tmp_path], nested=False)
    assert shown(flat) == ["a.mp4", "b.MOV"] and flat[1] == 3
    assert "deep/c.webm" not in shown(convert.find([tmp_path], out=str(tmp_path / "deep")))        # nor the folder chosen for them


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows'")
def test_a_link_back_to_the_folder_isn_t_followed(tmp_path):
    touch(tmp_path / "a.mov")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "all"), str(tmp_path)], check=True, capture_output=True)
    assert shown(convert.find([tmp_path])) == ["a.mov"]


def test_files_and_folders_dropped_together_give_each_clip_once(tmp_path):
    clip, text = touch(tmp_path / "in" / "a.mov"), touch(tmp_path / "notes.txt")
    clips, others, unread = convert.find([clip, text, tmp_path / "in", tmp_path / "gone.mov"])
    assert [c.path for c in clips] == [str(clip)] and others == 1 and unread == [str(tmp_path / "gone.mov")]


def test_copies_go_in_a_hap_folder_or_under_the_one_chosen(tmp_path):
    root, out = str(tmp_path / "Clips"), str(tmp_path / "Out")
    deep, alone = convert.Clip(os.path.join(root, "deep", "a.mov"), root), convert.Clip(os.path.join(root, "a.mov"))
    assert deep.folder() == os.path.join(root, "HAP", "deep") and deep.folder(out) == os.path.join(out, "Clips", "deep")
    assert alone.folder() == os.path.join(root, "HAP") and alone.folder(out) == out
    if os.name == "nt":                     # a whole drive dropped
        assert convert.Clip("D:\\a.mov", "D:\\").folder(out) == os.path.join(out, "D")


def test_what_ffmpeg_says_of_a_file_is_read():
    said = """Input #0, matroska,webm, from 'x.webm':
  Duration: 00:01:02.50, start: 0.000000, bitrate: 1391 kb/s
  Stream #0:0(und): Audio: opus, 48000 Hz, stereo, fltp
  Stream #0:1[0x2](eng): Video: vp9 (Profile 0), yuv420p(tv, progressive), 1920x1080, SAR 1:1 DAR 16:9, 30 fps (default)
    Metadata:
      alpha_mode      : 1
"""
    video = convert.described(said)
    assert (video.stream, video.codec, video.width, video.height, video.seconds) == (1, "vp9", 1920, 1080, 62.5)
    assert video.alpha and video.side_alpha and not video.matrix
    line = "  Stream #0:0[0x1]: Video: prores (4444) (ap4h / 0x68347061), yuva444p12le({}), 1278x718 [SAR 1:1 DAR 639:359], 25 fps\n"
    assert convert.described(line.format("tv, bt709, progressive")).matrix
    assert convert.described(line.format("bt470bg/unknown/unknown")).matrix
    assert not convert.described(line.format("unknown/bt709/bt709")).matrix and convert.described(line.format("progressive")).alpha
    cover = "  Stream #0:0: Video: mjpeg (Baseline), yuvj420p(pc, bt470bg/unknown/unknown), 600x600, 90k tbr (attached pic)\n"
    assert convert.described(cover) is None and convert.described("x.txt: Invalid data found") is None


# ------------------------------------------------------------ the copies
@needs_ffmpeg
def test_each_copy_has_every_frame_with_its_color_and_transparency(tmp_path):
    media = pytest.importorskip("lumensynth.media")
    pytest.importorskip("av")
    clear, hd, odd = tmp_path / "clear [1] & 50%.mov", tmp_path / "Été.mp4", tmp_path / "odd.mkv"
    ffmpeg(*color("64x48", "@0.5"), "-c:v", "qtrle", clear)
    ffmpeg(*color("1280x720"), "-vf", "scale=out_color_matrix=bt709", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-qp", "4", hd)   # HD that doesn't name its matrix
    ffmpeg(*color("62x46"), "-f", "lavfi", "-i", "sine=d=0.4", "-c:v", "libx264", "-pix_fmt", "yuv420p", odd)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    heard = []
    for clip, size, alpha in ((clear, (64, 48), 128), (hd, (1280, 720), 255), (odd, (64, 48), 255)):
        result = made(clip, progress=heard.append)
        assert result.state == convert.DONE and ("HAP Alpha" in result.text) == (alpha < 255), result
        m = media.open_media(result.path, wait=True)
        try:
            assert m.error is None and m.size == size and m.frames == 10
            pixel = m.frame(5)[size[1] // 2, size[0] // 2]
            assert all(abs(int(a) - b) <= 9 for a, b in zip(pixel, (200, 50, 25, alpha))), (clip.name, pixel)
        finally:
            m.close()
    assert heard and all(0 <= h <= 1 for h in heard)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before
    assert sorted(p.name for p in (tmp_path / "HAP").iterdir()) == sorted([clear.name, "Été.mov", "odd.mov"])       # no .part left


@needs_ffmpeg
def test_a_webm_keeps_its_transparency(tmp_path):
    clip = tmp_path / "clear.webm"
    ffmpeg(*color("64x48", "@0.5"), "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", clip)
    assert "HAP Alpha" in made(clip).text


@needs_ffmpeg
def test_a_clip_is_converted_again_only_once_it_changed(tmp_path):
    clip = tmp_path / "a.mov"
    ffmpeg(*color("64x48"), "-c:v", "qtrle", clip)
    first = made(clip)
    was = os.stat(first.path)
    again = made(clip)
    assert again.state == convert.SKIPPED and again.path == first.path and os.stat(first.path).st_mtime_ns == was.st_mtime_ns
    assert made(first.path).state == convert.SKIPPED                # HAP already
    ffmpeg("-y", *color("128x64"), "-c:v", "qtrle", clip)
    new = made(clip)
    assert new.state == convert.DONE and new.path == first.path and convert.look(FFMPEG, new.path)[0].width == 128


@needs_ffmpeg
def test_no_file_but_its_own_copy_is_replaced(tmp_path):
    (tmp_path / "1").mkdir()
    (tmp_path / "2").mkdir()
    clips = [tmp_path / "1" / "a.mov", tmp_path / "2" / "a.mov", tmp_path / "2" / "a.mkv"]
    for clip in clips:
        ffmpeg(*color("64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", clip)
    out = tmp_path / "out"
    mine = touch(out / "a.mov", "someone's")
    names = [os.path.basename(made(c, str(out)).path) for c in clips]
    assert names == ["a_mov.mov", "a_mov_2.mov", "a_mkv.mov"] and mine.read_text() == "someone's"
    assert [made(c, str(out)).state for c in clips] == [convert.SKIPPED] * 3
    same = made(clips[0], str(tmp_path / "1"))                       # chosen: the original's own folder
    assert os.path.basename(same.path) == "a_mov.mov"


@needs_ffmpeg
def test_the_script_s_copy_counts_as_one(tmp_path):
    clip = tmp_path / "a.mp4"
    ffmpeg(*color("64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", clip)
    (tmp_path / "HAP").mkdir()
    ffmpeg("-i", clip, "-c:v", "hap", "-pix_fmt", "rgba", tmp_path / "HAP" / "a.mov")       # as tools/to_hap.ps1 leaves it: nothing said
    assert made(clip).state == convert.SKIPPED
    clear = tmp_path / "a.mov"                                                              # as long, but with transparency
    ffmpeg(*color("64x48", "@0.5"), "-c:v", "qtrle", clear)
    os.utime(clear, (1e9, 1e9))
    other = made(clear)
    assert other.state == convert.DONE and os.path.basename(other.path) == "a_mov.mov"


@needs_ffmpeg
def test_a_folder_that_moved_isn_t_converted_again(tmp_path):
    clip = tmp_path / "here" / "a.mp4"
    clip.parent.mkdir()
    ffmpeg(*color("64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", clip)
    made(clip)
    clip.parent.rename(tmp_path / "there")
    assert made(tmp_path / "there" / "a.mp4").state == convert.SKIPPED


@needs_ffmpeg
def test_a_clip_that_can_t_be_converted_says_why_and_leaves_nothing(tmp_path):
    broken = touch(tmp_path / "broken.mov", "not a video")
    result = made(broken)
    assert result.state == convert.FAILED and "no video" in result.text and "Invalid data" in result.more
    assert made(tmp_path / "gone.mov").state == convert.FAILED
    clip = tmp_path / "a.mov"
    ffmpeg(*color("64x48"), "-c:v", "qtrle", clip)
    blocked = made(clip, str(touch(tmp_path / "a file")))               # the copies' folder can't be made
    assert blocked.state == convert.FAILED and blocked.more
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a file", "a.mov", "broken.mov"]


@needs_ffmpeg
def test_stop_ends_a_clip_under_way_and_drops_its_part(tmp_path):
    clip = tmp_path / "long.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=20", "-c:v", "libx264", "-preset", "ultrafast", clip)
    converter, under_way, results = convert.Converter(FFMPEG), threading.Event(), []
    worker = threading.Thread(target=lambda: results.append(converter.convert(convert.Clip(str(clip)), progress=lambda share: under_way.set())))
    worker.start()
    assert under_way.wait(60)
    converter.stop()
    worker.join(30)
    assert [r.state for r in results] == [convert.STOPPED] and list((tmp_path / "HAP").iterdir()) == []


# ------------------------------------------------------------ the window
# What Tk says when another program (a virus scanner) holds one of its own files for a moment: a plain one, its index
# of commands (tclIndex), and the first it reads (init.tcl, tk.tcl). Each was seen with that file held.
FILE_HELD = ("couldn't read file", 'invalid command name "tcl_findLibrary"', "Can't find a usable")


def tk_root(tries=5):
    """A Tk root. On a busy Windows PC, Tcl now and then can't read one of its own files, which is there a moment later."""
    for left in reversed(range(tries)):
        try:
            return tk.Tk()
        except tk.TclError as e:
            if not left or not any(said in str(e) for said in FILE_HELD):
                raise
            time.sleep(0.2)


@pytest.fixture
def shown_window():
    """The window, off the screen."""
    if os.name != "nt":
        pytest.skip("the window is checked on Windows")
    root = tk_root()
    root.geometry("700x600-6000+0")
    w = window.Window(root, FFMPEG)
    w.listen()
    yield w
    if w.converter is not None:
        w.converter.stop()
        until(w, lambda: w.converter is None)
    w._gone()


def until(w, done, seconds=60):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, (w.summary["text"], [r.result for r in w.rows.values()])
        w.root.update()
        time.sleep(0.01)


def drop(w, *paths):
    """Drop `paths` on the window as Explorer does."""
    kernel, user = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes = ctypes.c_uint, ctypes.c_size_t
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = (ctypes.c_void_p,)
    user.PostMessageW.argtypes = ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(map(str, paths)) + "\0\0").encode("utf-16-le")
    memory = kernel.GlobalAlloc(0x42, len(data))
    ctypes.memmove(kernel.GlobalLock(memory), data, len(data))
    kernel.GlobalUnlock(memory)
    assert user.PostMessageW(int(w.root.frame(), 16), 0x0233, memory, None)


def states(w):
    return {r.clip.shown.replace("\\", "/"): r.state for r in w.rows.values()}


def test_what_is_dropped_is_listed_and_the_nested_folders_come_and_go(shown_window, tmp_path):
    w = shown_window
    for name in ("Été a.mov", "notes.txt", "deep/b.mp4"):
        touch(tmp_path / name)
    drop(w, tmp_path)
    until(w, lambda: len(w.rows) == 2)
    assert w.summary["text"] == "2 clips to convert. 1 other file skipped" and w.go["state"] == "normal"
    w.deep.invoke()
    until(w, lambda: len(w.rows) == 1)
    w.deep.invoke()
    until(w, lambda: len(w.rows) == 2)
    w.list.selection_set(next(iter(w.rows)))
    w.leave_out()
    w.look_again()                                                      # as another folder for the copies does
    until(w, lambda: not w.looking)
    assert len(w.rows) == 1                                             # what was taken off stays off,
    drop(w, tmp_path)
    until(w, lambda: len(w.rows) == 2)                                  # until it is dropped again
    w.clear.invoke()
    assert not w.rows and w.go["state"] == "disabled"
    drop(w, tmp_path / "notes.txt")
    until(w, lambda: w.summary["text"] == "No videos in there. 1 other file skipped")


@needs_ffmpeg
def test_convert_goes_through_the_list_and_says_how_each_went(shown_window, tmp_path):
    w = shown_window
    ffmpeg(*color("64x48", "@0.5"), "-c:v", "qtrle", tmp_path / "a.mov")
    (tmp_path / "deep").mkdir()
    ffmpeg(*color("64x48"), "-c:v", "libx264", "-pix_fmt", "yuv420p", tmp_path / "deep" / "b.mp4")
    touch(tmp_path / "broken.mov")
    drop(w, tmp_path)
    until(w, lambda: len(w.rows) == 3)
    w.go.invoke()
    assert w.go["text"] == "Stop" and w.deep["state"] == "disabled"
    until(w, lambda: w.converter is None)
    assert states(w) == {"a.mov": convert.DONE, "broken.mov": convert.FAILED, "deep/b.mp4": convert.DONE}
    assert w.summary["text"].startswith("Finished. 2 converted (") and "1 failed" in w.summary["text"] and w.go["text"] == "Try again"
    assert (tmp_path / "HAP" / "a.mov").exists() and (tmp_path / "HAP" / "deep" / "b.mov").exists()
    ffmpeg("-y", *color("64x48"), "-c:v", "qtrle", tmp_path / "broken.mov")         # mended
    w.go.invoke()
    until(w, lambda: w.converter is None)
    assert set(states(w).values()) == {convert.DONE}
    ffmpeg(*color("64x48"), "-c:v", "qtrle", tmp_path / "new.mov")
    drop(w, tmp_path)                                                               # dropped again: what it holds now
    until(w, lambda: len(w.rows) == 4 and not w.looking)
    w.go.invoke()
    until(w, lambda: w.converter is None)
    assert states(w) == {"a.mov": convert.SKIPPED, "broken.mov": convert.SKIPPED, "deep/b.mp4": convert.SKIPPED, "new.mov": convert.DONE}


@needs_ffmpeg
def test_stop_leaves_the_clip_to_convert(shown_window, tmp_path):
    w = shown_window
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=20", "-c:v", "libx264", "-preset", "ultrafast", tmp_path / "long.mp4")
    drop(w, tmp_path / "long.mp4")
    until(w, lambda: w.rows and not w.looking)
    w.go.invoke()
    until(w, lambda: w.share > 0)
    w.go.invoke()
    until(w, lambda: w.converter is None)
    assert states(w) == {"long.mp4": convert.WAITING} and w.go["text"] == "Convert" and w.go["state"] == "normal"
    assert list((tmp_path / "HAP").iterdir()) == []
