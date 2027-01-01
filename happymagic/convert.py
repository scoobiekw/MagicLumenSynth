"""Find the videos in what was dropped, and convert each to HAP with ffmpeg.

Clips with transparency become HAP Alpha, the others plain HAP, as tools/to_hap.ps1 does. An original
is only ever read. A copy is written beside them in a HAP folder, or under a folder that was chosen, and
says in its own comment which clip it was made of: so a clip that hasn't changed isn't converted twice,
and nothing is replaced but HappyMagic's own copy of that same clip."""
import collections
import dataclasses
import hashlib
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import traceback

VIDEOS = frozenset((".mov .mp4 .m4v .mkv .avi .webm .mxf .wmv .mpg .mpeg .m2v .m2ts .mts .ts .flv .3gp .ogv .vob .dv").split())
FOLDER = "HAP"                  # the copies' folder, beside the originals
WAITING, DONE, CHECK, SKIPPED, FAILED, STOPPED = "waiting", "done", "check", "skipped", "failed", "stopped"
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {}
UNSEEN = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 4)


# ------------------------------------------------------------ what was dropped
@dataclasses.dataclass(frozen=True)
class Clip:
    path: str                   # the original, whole
    root: str | None = None     # the dropped folder it was found in; None for a file dropped itself

    @property
    def shown(self):
        """Its name, with the folders under the dropped one."""
        return os.path.relpath(self.path, self.root) if self.root else os.path.basename(self.path)

    def folder(self, out=None):
        """Where its copy goes: a HAP folder beside the original (inside the folder dropped), or
        under `out`, in a folder named as the one dropped. Folders inside folders are kept."""
        here = os.path.dirname(self.path)
        if self.root is None:
            return out or os.path.join(here, FOLDER)
        name = os.path.basename(self.root) or re.sub(r"\W", "", self.root) or "Clips"      # a whole drive: its letter
        top = os.path.join(out, name) if out else os.path.join(self.root, FOLDER)
        return os.path.normpath(os.path.join(top, os.path.relpath(here, self.root)))


def key(path):
    """One spelling of a path, to tell whether two are the same file."""
    return os.path.normcase(os.path.abspath(path))


def find(paths, nested=True, out=None, stop=lambda: False):
    """([Clip], the number of other files left out, [what couldn't be read]) in the dropped `paths`, each
    clip once. `nested`: in the folders inside a dropped folder too. The folders the copies go in
    aren't looked in, nor hidden ones (a drive's recycle bin), nor links to other folders (they can go round)."""
    clips, others, unread, seen = [], 0, [], set()

    def take(path, root):
        nonlocal others
        name = os.path.basename(path)
        if os.path.splitext(name)[1].lower() not in VIDEOS or name.startswith("._"):     # (a Mac's notes on a file)
            others += 1
        elif key(path) not in seen:
            seen.add(key(path))
            clips.append(Clip(path, root))

    for path in map(os.path.abspath, paths):
        if stop():
            break
        if not os.path.isdir(path):
            if os.path.exists(path):
                take(path, None)
            else:
                unread.append(path)
            continue
        ours = {key(os.path.join(path, FOLDER))} | ({key(out)} if out else set())
        for here, folders, files in os.walk(path, onerror=lambda e: unread.append(e.filename)):
            if stop():
                break
            folders[:] = sorted((f for f in folders if nested and key(os.path.join(here, f)) not in ours
                                 and not os.path.isjunction(os.path.join(here, f)) and not _unseen(os.path.join(here, f))), key=str.lower)
            for name in sorted(files, key=str.lower):
                take(os.path.join(here, name), path)
    return clips, others, unread


def _unseen(folder):
    try:
        return getattr(os.lstat(folder), "st_file_attributes", 0) & UNSEEN == UNSEEN
    except OSError:
        return False


# ------------------------------------------------------------ ffmpeg
def ffmpeg():
    """The ffmpeg to use: the one inside the exe, one beside it, or the computer's. None without one."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    inside = os.path.join(getattr(sys, "_MEIPASS", ""), name) if getattr(sys, "frozen", False) else ""
    beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), name)
    return next((p for p in (inside, beside) if p and os.path.isfile(p)), None) or shutil.which("ffmpeg")


def refusal(tool):
    """Why `tool` can't convert to HAP, or ""."""
    if not tool:
        return "ffmpeg is missing, which does the converting."
    try:
        said = subprocess.run([tool, "-v", "quiet", "-encoders"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=60, **QUIET).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return f"ffmpeg doesn't start: {e}"
    return "" if re.search(r"^\s*V\S*\s+hap\s", said, re.M) else f"This ffmpeg can't write HAP: {tool}"


@dataclasses.dataclass(frozen=True)
class Video:
    """What ffmpeg says of a file's first picture stream."""
    stream: int
    codec: str
    pixels: str                 # ffmpeg's name of the pixel format
    width: int
    height: int
    matrix: bool                # whether the file names its color matrix
    side_alpha: bool            # WebM's transparency, in a side stream that only the libvpx decoders read
    seconds: float | None
    comment: str

    @property
    def alpha(self):
        return self.side_alpha or bool(re.match(r"yuva|rgba|argb|bgra|abgr|gbrap|ya\d", self.pixels))


_STREAM = re.compile(r"^  Stream #0:(\d+)(?:\[\w+\])?(?:\([^)]*\))?: (\w+): (\w+)(.*)")
_PICTURE = re.compile(r", (\w+)(?:\(([^()]*)\))?, (\d+)x(\d+)\b")
_MATRIX = re.compile(r"(?:^|, )(?:bt\d|fcc|smpte|ycgco|gbr|chroma-derived|ictcp)")


def described(said):
    """The Video in what `ffmpeg -i` said of a file, or None when it has no picture. A cover picture
    isn't one."""
    found, alpha = None, False
    for line in said.splitlines():
        if line.startswith("  Stream #0:"):
            if found:
                break
            m = _STREAM.match(line)
            picture = m and m[2] == "Video" and "(attached pic)" not in line and _PICTURE.search(m[4])
            if picture and int(picture[3]) and int(picture[4]):
                found = m, picture
        elif found and re.match(r"\s+alpha_mode\s*: 1\s*$", line, re.I):
            alpha = True
    if not found:
        return None
    m, (pixels, colors, width, height) = found[0], found[1].groups()
    time = re.search(r"^  Duration: (\d+):(\d+):([\d.]+)", said, re.M)
    comment = re.search(r"^    comment\s*: (.*)", said, re.M | re.I)
    return Video(int(m[1]), m[3], pixels, int(width), int(height), bool(_MATRIX.search(colors or "")),
                 alpha and m[3] in ("vp8", "vp9"), int(time[1]) * 3600 + int(time[2]) * 60 + float(time[3]) if time else None,
                 comment[1].strip() if comment else "")


def look(tool, path):
    """(the Video in the file `path` or None, what ffmpeg said was wrong)."""
    done = subprocess.run([tool, "-hide_banner", "-nostdin", "-i", path], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL, timeout=120, **QUIET)
    said = [s for s in done.stderr.splitlines() if s.strip() and not s.startswith(" ") and "At least one output file" not in s
            and not s.startswith("Input #0")]
    return described(done.stderr), "\n".join(said[-20:])


def arguments(tool, path, video, part, comment):
    """ffmpeg's command for the copy `part` of the clip at `path`."""
    decoder = ["-c:v", "libvpx-vp9" if video.codec == "vp9" else "libvpx"] if video.side_alpha else []
    # HD video that doesn't name its color matrix is BT.709; ffmpeg would take it for BT.601
    matrix = ":in_color_matrix=bt709" if not video.matrix and video.height >= 720 else ""
    # HAP's blocks are 4 x 4 pixels: another size is stretched up to the next multiple of 4. The scale goes
    # by the size it is given, as ffmpeg has by then turned a clip that was filmed upright
    scale = f"scale=ceil(iw/4)*4:ceil(ih/4)*4:flags=bicubic+accurate_rnd+full_chroma_int{matrix},format=rgba"
    return [tool, "-nostdin", "-y", "-v", "error", "-nostats", "-progress", "pipe:1", *decoder, "-i", path,
            "-map", f"0:{video.stream}", "-map", "0:a?", "-c:a", "pcm_s16le", "-fps_mode", "passthrough", "-vf", scale,
            "-c:v", "hap", "-format", "hap_alpha" if video.alpha else "hap", "-chunks", "4",
            "-metadata", f"comment={comment}", "-f", "mov", part]


# ------------------------------------------------------------ a clip's copy
def marks(path, out=None):
    """(which clip, as it is now): what a copy's comment says it was made of. Beside the originals the
    file's name says which, so the folder can move, or its drive get another letter; in a folder that was
    chosen (`out`), where clips of any folder meet, its whole path does."""
    at = os.stat(path)
    which = hashlib.sha1((key(path) if out else os.path.basename(key(path))).encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return f"HappyMagic {which}", f"{at.st_size} {int(at.st_mtime)}"


def place(tool, clip, video, out=None):
    """(the path for `clip`'s copy, whether it is there already, made of the clip as it is now). Another
    file of that name is left alone: the copy is then called after its type too (clip_mp4.mov), or numbered."""
    folder, (name, kind) = clip.folder(out), os.path.splitext(os.path.basename(clip.path))
    which, now = marks(clip.path, out)
    for n in range(1000):
        to = os.path.join(folder, name + ("" if n == 0 else f"_{kind[1:]}" if n == 1 else f"_{kind[1:]}_{n}") + ".mov")
        if not os.path.exists(to):
            return to, False
        if key(to) == key(clip.path) or not os.path.isfile(to):
            continue
        there, _ = look(tool, to)
        if there is None:
            continue
        if there.comment.startswith(which + " "):
            return to, there.comment == f"{which} {now}"
        if not out and not there.comment and there.codec == "hap" and os.path.getmtime(to) >= os.path.getmtime(clip.path) \
                and abs((there.seconds or 0) - (video.seconds or 0)) < 0.1 and there.alpha == video.alpha \
                and {there.width, there.height} == {math.ceil(n / 4) * 4 for n in (video.width, video.height)}:
            return to, True                         # to_hap.ps1's copy of it
    raise OSError(f"Too many files are called {name} in {folder}")


@dataclasses.dataclass
class Result:
    state: str
    text: str                   # a line for the list
    more: str = ""              # what ffmpeg said, whole
    path: str | None = None     # the copy
    size: int = 0


class Converter:
    """Converts one clip at a time with `tool`; stop() from any thread ends the one under way."""

    def __init__(self, tool):
        self.tool = tool
        self.lock = threading.Lock()
        self.running = None
        self.stopped = False

    def stop(self):
        with self.lock:
            self.stopped = True
            if self.running is not None and self.running.poll() is None:
                self.running.terminate()

    def convert(self, clip, out=None, progress=lambda share: None):
        """`clip`'s copy made: a Result, whatever happens. `progress` is told how far along it is, 0 to 1."""
        try:
            return self._convert(clip, out, progress)
        except subprocess.TimeoutExpired:
            return Result(FAILED, "Failed: ffmpeg took too long to open it")
        except OSError as e:
            what = e.strerror or str(e)
            return Result(FAILED, f"Failed: {what}", "\n".join(filter(None, (what, e.filename and str(e.filename)))))
        except Exception as e:                      # the rest of the list goes on
            return Result(FAILED, f"Failed: {type(e).__name__}: {e}", traceback.format_exc())

    def _convert(self, clip, out, progress):
        video, said = look(self.tool, clip.path)
        if video is None:
            os.stat(clip.path)                      # gone, or not ours to read: say that
            return Result(FAILED, "Failed: no video in it that ffmpeg can read", said)
        if video.codec == "hap":
            return Result(SKIPPED, "Skipped: it is HAP already")
        to, there = place(self.tool, clip, video, out)
        if there:
            return Result(SKIPPED, "Skipped: converted already", path=to)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        part = to + ".part"
        try:
            code, frames, said = self._run(arguments(self.tool, clip.path, video, part, " ".join(marks(clip.path, out))), video, progress)
            if self.stopped:
                return Result(STOPPED, "Stopped")
            if code or not frames:
                why = said.strip().splitlines()[-1:] or [f"ffmpeg ended with code {code}" if code else "it has no pictures"]
                return Result(FAILED, f"Failed: {why[0]}", said)
            try:
                os.replace(part, to)
            except PermissionError:
                return Result(FAILED, "Failed: the copy from before is open in another program", to)
        finally:
            if os.path.exists(part):
                os.remove(part)
        size = os.path.getsize(to)
        text = f"{'HAP Alpha' if video.alpha else 'HAP'}, {megabytes(size)}"
        if video.width % 4 or video.height % 4:
            text += f", stretched from {video.width} x {video.height} (HAP needs multiples of 4)"
        if said:
            return Result(CHECK, f"Done, but watch it once: {said.splitlines()[0]}", said, to, size)
        return Result(DONE, f"Done: {text}", path=to, size=size)

    def _run(self, command, video, progress):
        """(ffmpeg's exit code, the frames it wrote, its errors)."""
        with self.lock:
            if self.stopped:
                return 1, 0, ""
            p = self.running = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                                text=True, encoding="utf-8", errors="replace", **QUIET)
        said, frames = collections.deque(maxlen=40), 0
        reader = threading.Thread(target=lambda: said.extend(s.rstrip() for s in p.stderr if s.strip()), daemon=True)
        reader.start()
        for line in p.stdout:
            name, _, value = line.strip().partition("=")
            if name == "frame" and value.isdigit():
                frames = int(value)
            elif name == "out_time_us" and value.isdigit() and video.seconds:
                progress(min(1.0, int(value) / 1e6 / video.seconds))
        code = p.wait()
        reader.join()
        p.stdout.close()
        p.stderr.close()
        with self.lock:
            self.running = None
        return code, frames, "\n".join(said)


def megabytes(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{math.ceil(size / 1e6)} MB"
