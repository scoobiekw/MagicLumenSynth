"""Video sends: the host's senders for its Output modules, over Spout (Windows) and Syphon (macOS).

A sender is opened by system ("spout" or "syphon") and name, and is sent a moderngl RGBA8
texture (sRGB, straight alpha, GL's bottom-up rows) once a frame; the frame is turned the right
way up for the receiver here. Neither library is needed to import this module or to run the
host: each is imported when a sender of its system is first opened, and where it is missing the
Output reports why and sends nothing.

Video Out sends over the host's video system (Sends.system): Spout on Windows, Syphon on macOS,
chosen by platform at run time and never stored in a patch, so a patch made on one sends on
the other.

Senders belong to the Host, not to a patch, so loading a patch that sends under the same name
keeps the same sender (receivers stay connected) instead of opening a second one beside it.

Adapted from Magic Moire Studio's live_output.py and the host prototype's Spout Out (copied, not
imported).
"""
import sys

import numpy as np

from .projectors import Projectors
from .screens import Screens

GL_TEXTURE_2D = 0x0DE1
SYSTEMS = {"spout": "Spout", "syphon": "Syphon"}


def video_system(platform=None):
    """The system Video Out sends over on `platform` (sys.platform by default): Syphon on
    macOS, Spout elsewhere (off Windows, opening a Spout sender says why it can't)."""
    return "syphon" if (platform or sys.platform) == "darwin" else "spout"


class Unavailable(RuntimeError):
    """A send system this computer can't use (wrong platform, or its library isn't installed)."""


class SpoutSender:
    """Shares the texture on the GPU (no copy back to the CPU). Needs the GL context current."""

    def __init__(self, name):
        try:
            import SpoutGL
        except ImportError as e:
            raise Unavailable(f"Spout needs Windows and SpoutGL ({e})") from e
        self.name = name
        self.sender = SpoutGL.SpoutSender()
        self.sender.setSenderName(name)

    def send(self, texture):
        w, h = texture.size
        # GL rows are bottom-up and Spout's shared textures top-down: Spout inverts it
        self.sender.sendTexture(texture.glo, GL_TEXTURE_2D, w, h, True, 0)
        self.sender.setFrameSync(self.name)         # receivers waiting on our frames go on

    def release(self):
        self.sender.releaseSender()


class SyphonSender:
    """Reads the frame back and publishes it through a Syphon Metal server."""

    def __init__(self, name):
        try:
            import syphon
            from syphon.utils.numpy import copy_image_to_mtl_texture
            from syphon.utils.raw import create_mtl_texture
        except ImportError as e:
            raise Unavailable(f"Syphon needs macOS and syphon-python ({e})") from e
        self._copy, self._create = copy_image_to_mtl_texture, create_mtl_texture
        self.server = syphon.SyphonMetalServer(name)
        self.texture, self._size = None, None

    @property
    def name(self):
        return self.server.name

    def send(self, texture):
        w, h = texture.size
        self.send_image(np.frombuffer(texture.read(alignment=1), np.uint8).reshape(h, w, 4)[::-1])

    def send_image(self, image):
        """Publish an (height, width, 4) uint8 RGBA image, top row first."""
        h, w = image.shape[:2]
        if self.texture is None or self._size != (w, h):
            self.texture, self._size = self._create(self.server.device, w, h), (w, h)
        self._copy(np.ascontiguousarray(image), self.texture)
        self.server.publish_frame_texture(self.texture)

    def release(self):
        self.server.stop()


def open_sender(system, name):
    """A sender of `system` named `name`. Raises Unavailable."""
    if system == "spout":
        if sys.platform != "win32":
            raise Unavailable("Spout is Windows only")
        return SpoutSender(name)
    if system == "syphon":
        if sys.platform != "darwin":
            raise Unavailable("Syphon is macOS only")
        return SyphonSender(name)
    raise Unavailable(f"unknown send system {system!r}")


class Sends:
    """The host's senders, by (system, name), opened with `open_sender(system, name)` when an
    Output first asks for one. `system` is the video system the Outputs send over, for
    `platform` (video_system). Within a frame a name is one Output's: another Output asking for
    it sends nothing and says why. end_frame() releases the senders no Output used that frame."""

    def __init__(self, open_sender=open_sender, platform=None, screens=None, projectors=None):
        self.open_sender = open_sender
        self.system = video_system(platform)
        self.screens = Screens(platform) if screens is None else screens   # the Full Screen windows
        # the Mappings' projector windows (none until the app enables them: headless)
        self.projectors = Projectors(platform) if projectors is None else projectors
        self.senders = {}           # (system, name) -> sender
        self.unavailable = {}       # system -> why (asked once)
        self.status = {}            # Output's instance id -> {system, sender, sending, error}
        self._used = {}             # (system, name) -> instance id, this frame

    def _sender(self, system, name, owner):
        key = (system, name)
        self.status[owner] = {"system": system, "sender": name, "sending": False, "error": None}
        if key in self._used and self._used[key] != owner:
            self.status[owner]["error"] = (f"{self._used[key]} already sends as {SYSTEMS.get(system, system)} "
                                           f"{name!r}: give this Output another sender name")
            return None
        self._used[key] = owner
        if key not in self.senders:
            if system in self.unavailable:
                self.status[owner]["error"] = self.unavailable[system]
                return None
            try:
                self.senders[key] = self.open_sender(system, name)
            except Unavailable as e:
                self.unavailable[system] = self.status[owner]["error"] = str(e)
                return None
            except Exception as e:          # a sender that won't open mustn't stop the show
                self.status[owner]["error"] = f"couldn't open {SYSTEMS.get(system, system)} sender {name!r}: {e}"
                return None
        return self.senders[key]

    def open(self, system, name, owner):
        """Open (or keep) `owner`'s sender without sending: warm-up, off air."""
        self._sender(system, name, owner)

    def send(self, system, name, texture, owner):
        """Send `texture` (RGBA8, sRGB, straight alpha, bottom-up) as `owner`'s frame."""
        sender = self._sender(system, name, owner)
        if sender is None:
            return
        try:
            sender.send(texture)
            self.status[owner]["sending"] = True
        except Exception as e:
            self.status[owner]["error"] = f"{SYSTEMS.get(system, system)} send failed: {e}"

    def end_frame(self, owners):
        """Release the senders no Output used since the last end_frame; forget the status of
        Outputs not in `owners` (the running patch's)."""
        for key in [k for k in self.senders if k not in self._used]:
            self._release(key)
        self._used = {}
        self.status = {k: v for k, v in self.status.items() if k in owners}
        self.screens.end_frame(owners)
        self.projectors.end_frame(owners)       # after every send: the projector windows draw and swap

    def _release(self, key):
        sender = self.senders.pop(key)
        try:
            sender.release()
        except Exception:
            pass

    def release(self):
        self.projectors.release()
        self.screens.release()
        for key in list(self.senders):
            self._release(key)
        self._used, self.status = {}, {}
