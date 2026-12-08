"""PROTOTYPE (#25): receive the host's Spout output in this (separate) process and save a PNG.

    python -m host.spout_check out.png [sender name]
"""
import sys
import time

import moderngl
import numpy as np
import SpoutGL
from PIL import Image


def main():
    out = sys.argv[1]
    name = sys.argv[2] if len(sys.argv) > 2 else "LumenSynth prototype"
    ctx = moderngl.create_standalone_context(require=330)   # Spout needs a current GL context
    rx = SpoutGL.SpoutReceiver()
    rx.setReceiverName(name)
    buf = None
    deadline = time.time() + 10
    while time.time() < deadline:
        ok = rx.receiveImage(buf, 0x1908, False, 0)        # GL_RGBA
        if rx.isUpdated():
            w, h = rx.getSenderWidth(), rx.getSenderHeight()
            buf = np.zeros(w * h * 4, np.uint8)
            continue
        if ok and buf is not None and buf.any():
            img = buf.reshape(h, w, 4)
            Image.fromarray(img).save(out)
            print(f"received {w}x{h} from '{name}': rgb mean {img[..., :3].mean():.1f}, alpha mean {img[..., 3].mean():.1f}")
            return 0
        time.sleep(0.02)
    print("no frame received")
    ctx.release()
    return 1


if __name__ == "__main__":
    sys.exit(main())
