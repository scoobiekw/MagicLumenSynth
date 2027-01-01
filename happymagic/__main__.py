"""python -m happymagic [file or folder ...]: the window, with those in it.

--self-test <report.json> converts a clip of its own without a window, and says whether that worked: exit 0 or 1."""
import json
import os
import subprocess
import sys
import tempfile

from happymagic import convert
from happymagic import window


def self_test(report):
    tool = convert.ffmpeg()
    said = {"ffmpeg": tool, "error": convert.refusal(tool)}
    if not said["error"]:
        with tempfile.TemporaryDirectory() as folder:
            clip = os.path.join(folder, "clip.mov")
            subprocess.run([tool, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=c=red@0.5:s=64x48:r=25:d=0.4,format=rgba",
                            "-c:v", "qtrle", clip], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, **convert.QUIET)
            result = convert.Converter(tool).convert(convert.Clip(clip))
            said |= {"state": result.state, "text": result.text, "more": result.more}
            if result.state != convert.DONE or "HAP Alpha" not in result.text:
                said["error"] = result.text
    with open(report, "w", encoding="utf-8") as f:
        json.dump(said, f, indent=1)
    return 1 if said["error"] else 0


def main(args):
    if args[:1] == ["--self-test"]:
        return self_test(args[1])
    check = args[1] if args[:1] == ["--check"] else None        # (tools/check_happymagic.py)
    window.run(args[2:] if check else args, check)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
