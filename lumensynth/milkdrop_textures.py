"""Where a MilkDrop preset's shaders find the images they read (sampler_<name>): a file of that
name beside the preset, in a folder above it, or in a textures folder of one of those, as
MilkDrop looks; rand<NN>[_<prefix>] reads one of them (of that prefix) at random.
milkdrop_host.py reads them, milkdrop_sources.py gathers them for File > Add shader."""
import random
import re
from pathlib import Path

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".tga", ".bmp", ".dds", ".gif")
_RAND = re.compile(r"rand\d\d(?:_(\w+))?")


def reads(name, filename):
    """Whether texture `name` may read an image file called `filename`: one of that name, or for
    rand<NN>[_<prefix>] any image (of that prefix)."""
    stem = Path(filename).stem.lower()
    m = _RAND.fullmatch(name.lower())
    if m is None:
        return stem == name.lower()
    return m[1] is None or stem.startswith(m[1])


def candidates(name, dirs):
    """The image files a texture `name` could read in `dirs` or their textures folders: for a
    plain name the first named so (any of IMAGE_EXTENSIONS, ignoring case), for rand<NN>[_<prefix>]
    every one (of that prefix), as MilkDrop picks among them. ([files], random?)."""
    rand = _RAND.fullmatch(name.lower()) is not None
    seen = []
    for d in dirs:
        for folder in (Path(d), Path(d) / "textures", Path(d) / "Textures"):
            if not folder.is_dir():
                continue
            try:
                files = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTENSIONS and p.is_file())
            except OSError:
                continue
            for p in files:
                if not reads(name, p.name):
                    continue
                if not rand:
                    return [p], False
                if p not in seen:
                    seen.append(p)
    return seen, rand


def find_image(name, dirs):
    """An image file named `name` (any of IMAGE_EXTENSIONS, ignoring case) in `dirs` or their
    textures folders, or for rand<NN>[_<prefix>] a random one (of that prefix); None if none."""
    files, rand = candidates(name, dirs)
    if not files:
        return None
    return random.Random(name.lower()).choice(files) if rand else files[0]
