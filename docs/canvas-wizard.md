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
      overlap between neighbours in px), or one wall controller or processor input (its px),
      or neither.
   3. **The canvas**. The wizard says:

      - what a frame costs now: the GPU's time and the frame thread's CPU time;
      - the surface's own px in the feed: three 1920 × 1080 projectors blended with 240 px
        overlaps light 5280 × 1080, of which a 3:1 surface is 3240 × 1080;
      - the canvas to set. If the computer can draw the surface's own px at the frame rate, that is
        the canvas. If not, it is the largest canvas of the same shape that the computer can draw in
        time, and the Outputs scale it up;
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

- **Mappings** draw at their projector's own resolution, sampling the part of the canvas their
  surfaces show: on three 1920 × 1080 projectors side by side, a Mapping showing a third of a
  2880 × 540 canvas (960 × 540) draws it ×2 each way, and the warp shapes it to the wall. Nothing
  to set: the wizard lists each factor (two factors when a Mapping stretches the picture).
- **Combine** tiles Mappings for a splitter or wall controller, each at its own size: the
  scaling is its Mappings'.
- **Video Out, NDI Out and Full Screen** send the canvas as it is; a wall controller or
  processor scales it to its input. A 3:1 surface in a UHD input is 3840 × 1280, with black
  above and below.

Scaling up is a trade: a canvas drawn smaller and scaled up keeps the frame rate and gives up
some sharpness. A canvas larger than the surface's own px costs GPU time for pixels no projector
shows, so the wizard never offers one.

## Measured: the performance instrument patch

`patches/performance_instrument.json`, headless (`tools/frame_profile.py`), on the development PC
(Ryzen 7 5800X3D, RTX 2080 Ti), with nothing else on the GPU (Resolume closed, the CI runner
idle), 2026-12-16. Its inputs (cameras, NDI) were absent, so each shows black: the patch's own
passes, not its sources' decoding.

| Canvas (3:1) | Mpx | GPU, whole frame | GPU, sum of passes | Frame thread CPU |
|---|---|---|---|---|
| 1920 × 640 | 1.23 | 6.1 ms | 5.3 ms | 10.1 ms |
| 2880 × 960 | 2.76 | 6.8 ms | 7.4 ms | 11.8 ms |
| 3840 × 1280 | 4.92 | 9.1 ms | 15.6 ms | 11.3 ms |
| 4800 × 1600 | 7.68 | 14.4 ms | 22.3 ms | 10.6 ms |
| 5760 × 1920 | 11.06 | 23.4 ms | (205 ms once) | 13.3 ms |

What it shows:

- **The CPU is this patch's limit at small canvases.** The frame thread spends 10–13 ms a frame
  at every canvas: the per-frame Python of its 68 running modules (graph, MilkDrop's per-frame
  values, parameters, routers; no one hotspot). At 60 fps and 90 % headroom the budget is 15 ms.
- **The GPU's time grows about 2.2 ms per million pixels** above 3840 × 1280; below that the
  GPU spends much of the frame waiting for the frame thread, so its time hardly moves.
- **Timer queries count the GPU's waits too.** Both columns include time the GPU sat idle
  while the frame thread prepared the next pass, so a CPU-bound patch reads high; the line
  through two canvases (the wizard's second run) puts that wait in the part per frame.
- **Past about 10 Mpx, memory runs out.** One run at 5760 × 1920 took 200 ms frames, and
  7680 × 2560 grew past 15 GB: the patch's histories (Delay, Feedback) are kept per canvas
  pixel.

## On the show laptop

These numbers are estimates: the show laptop (ROG Zephyrus, RTX 2070 Super Max-Q) has not been
measured. They take the development PC's figures, halve the GPU's speed, and guess 14–18 ms for the
laptop's slower CPU. Run the wizard on the laptop itself before the show, so it measures there.

| Frame rate | Budget at 90 % | Largest 3:1 canvas (GPU about 4.4 ms per Mpx) | CPU |
|---|---|---|---|
| 60 fps | 15 ms | 2880 × 960 (about 12 ms) | likely over: 14–18 ms |
| 50 fps | 18 ms | 3240 × 1080 (about 15 ms) | likely fits |
| 30 fps | 30 ms | 4320 × 1440 (about 27 ms) | fits |

So, for this patch on the laptop: **3240 × 1080 at 50 fps**, scaled up to the projectors or
the wall controller, should be the safe choice. 60 fps needs the patch's CPU work cut first, and the
canvas is then 2880 × 960. 30 fps allows 4320 × 1440, for a sharper show that moves less smoothly.
