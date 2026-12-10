"""TEMPORARY diagnostic for PR 135 (Mesa/Apple read zeros from the Tracker's mask): fails on purpose
with what the GL driver did. Removed before merging."""
import numpy as np

from test_lumensynth_tracker import GREEN, RED, Rig, ctx, picture  # noqa: F401


def test_diag(ctx):  # noqa: F811
    pic = picture((RED, (40, 36)), (GREEN, (88, 36)))
    with Rig(ctx, pic, key="colour", hue=0.0, tolerance=0.08, soften=0.0) as r:
        m = r.settle()
        g = r.host.graph
        inst = g.instances["tracker1"]
        info = {"renderer": ctx.info["GL_RENDERER"], "err0": ctx.error, "inst_error": inst.error,
                "watched": sorted(p for i, p in g.watched if i == "tracker1"), "m": m}
        pic_out = r.host.read_output("tracker1")
        info["err1"] = ctx.error
        info["picture"] = pic_out[36, 40].tolist()
        mask = r.host.read_output("tracker1", "mask")
        info["err2"] = ctx.error
        info["mask1"] = mask[36, 40].tolist()
        r.host.run_frame()
        info["err3"] = ctx.error
        info["mask2"] = r.host.read_output("tracker1", "mask")[36, 40].tolist()
        info["around"] = r.host.read_output("tracker1", "around")[36, 40].tolist()
        info["err4"] = ctx.error
        info["inst_error2"] = inst.error
        info["uniforms"] = sorted(k for k in inst.program)
        info["fbo_attachments"] = len(inst.fbo.color_attachments)
        assert False, repr(info)
