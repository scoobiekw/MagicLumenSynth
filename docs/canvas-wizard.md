# The Canvas wizard: any projection surface, the frame rate, and what the projectors take

Use the Canvas wizard when you set up the show computer at a projection rig. It suggests the size to
draw the patch at (the **canvas**) so the show stays smooth, and shows how that canvas reaches the
projectors or the wall controller. Smooth comes first and sharp second: if the computer can't draw
the surface at its full resolution, it draws a smaller canvas and the Outputs scale it up.

## At the venue

1. Open the show patch and put its heaviest look on air. What isn't on air doesn't run, so the wizard
   can't measure it.
2. In **File > Settings > Rendering**, check the **frame rate** the show runs at and the **headroom**,
   the share of each frame that drawing may use (90 % by default).
3. Open **File > Canvas wizard…** (also in **Edit > Canvas size**) and fill in:
   1. **The surface**: its shape, width to height. A wall 12 m by 4 m is 12:4, which is 3:1;
      its size in px works too.
   2. **What feeds it**: projectors (how many across and down, each one's resolution, and the
      overlap between neighbors in px), or one wall controller or processor input (its px),
      or neither.
   3. **The canvas**. The wizard says:

      - what a frame costs now: the GPU's time and the frame thread's CPU time;
      - the surface's own px in the feed: three 1920 × 1080 projectors blended with 240 px
        overlaps light 5280 × 1080, of which a 3:1 surface is 3240 × 1080;
      - the canvas to set. If the computer can draw the surface's own px at the frame rate, that is
        the canvas. If not, it is the largest canvas of the same shape that the computer can draw in
        time, and the Outputs scale it up. It is never larger than the graphics card can draw;
      - a warning, where the patch's pictures at that canvas may not fit what the card has free. The
        wizard picks the canvas by the time a frame takes, not by graphics memory. You can set it
        anyway, or type a smaller size in **Edit > Canvas size > Custom…**;
      - each canvas of that shape, with the GPU time predicted for it;
      - each Output, and how much it scales the canvas now and at the canvas to set.
4. **Set** the canvas. Run the wizard again: it has now measured at two canvases, so its
   prediction is more accurate (see below). Set the canvas again if its suggestion has changed.

If the wizard says the **CPU** is over the budget, a smaller canvas won't help: the processor's own
work on each frame takes too long at any size. The wizard names a frame rate the patch can keep. Set
that in **File > Settings > Rendering**, or make the patch lighter.

## How it decides

The rest of this page is the detail, for anyone who wants to know where the numbers come from.

A frame is two jobs side by side: the CPU's work (on one thread, the **frame thread**) and the GPU's
drawing. The frame rate holds while each fits in the
budget, headroom × 1/fps (15 ms at 60 fps and 90 %). The canvas changes only the GPU's share.

The GPU's time is measured as the sum of each module's passes, with timer queries read four
frames late, so measuring never makes the frame thread wait. One timer round
the whole frame would also count the time the GPU waits for the frame thread to send it work,
which on a patch the CPU holds back is most of the frame. The Outputs' own passes aren't counted:
they draw at their projectors' size, not the canvas's, and while a projector window is still
showing the last frame they wait for the screen's refresh.

The GPU's time has two parts: one that is the same at any canvas, and one that grows with the number
of pixels. After measuring at one canvas, the wizard can't tell them apart, so it assumes that all of
the time grows with the pixels. That overestimates a larger canvas, which is the safe side to be wrong
on. After measuring at two canvases or more, it can separate the two parts. It remembers what it
measured at each canvas the patch ran at.

## Scaling to the projectors

- **Viewport Outs** draw at their projector's own resolution, sampling the part of the canvas their
  surfaces show: on three 1920 × 1080 projectors side by side, a Viewport Out showing a third of a
  2880 × 540 canvas (960 × 540) draws it ×2 each way, and the warp shapes it to the wall. Nothing
  to set: the wizard lists each factor (two factors when a Viewport Out stretches the picture).
- **Combine** tiles Viewport Outs for a splitter or wall controller, each at its own size: the
  scaling is its Viewport Outs'.
- **Video Out, NDI Out and Full Screen** send the canvas as it is; a wall controller or
  processor scales it to its input. A 3:1 surface in a UHD input is 3840 × 1280, with black
  above and below.

Scaling up is a trade: a canvas drawn smaller and scaled up keeps the frame rate and gives up
some sharpness. A canvas larger than the surface's own px costs GPU time for pixels no projector
shows, so the wizard never offers one.
