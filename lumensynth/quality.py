"""Quality: File > Settings' trade between how exactly a frame is drawn and how fast.

A level sets, for every patch:
  wires         how a picture wire's texture keeps each channel (graph.py): "f4", a 32-bit float, or
                "f2", a 16-bit float, which is half the memory the GPU moves for every pass that
                reads or draws one and still far finer than the 8 bits an Output sends. Wires of
                the other kinds (phase, coordinates, polarization) are 32-bit at every level:
                their numbers are positions and angles, where 16 bits would show.
  preview_every what is only previewed, not on air (on_air.py), runs every n-th frame. Above 1 a
                preview is cheaper but no longer what going on air will give: a module that
                counts frames (a Feedback's trails, a Delay) moves at 1/n of its speed. So only
                the lowest level does it: a look is built in a Viewer beside what is on air.

LEVELS, lowest first. EXACT is the level a Host without a settings folder runs at (tests,
scripts): every number as the modules give it. DEFAULT is the app's until the performer picks.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Quality:
    name: str               # as the page shows it
    wires: str              # a picture wire's texture: moderngl's dtype
    preview_every: int
    says: str               # what the page says of it


LEVELS = {
    "low": Quality("Low", "f2", 2, "16-bit picture wires, and previews at half the frame rate: what a Viewer "
                                   "shows off air moves at half speed where it counts frames (feedback, delays)"),
    "medium": Quality("Medium", "f2", 1, "16-bit picture wires: about a quarter less GPU work, nothing to see"),
    "high": Quality("High", "f4", 1, "32-bit picture wires: every number as the modules give it"),
}
EXACT = "high"
DEFAULT = "medium"
