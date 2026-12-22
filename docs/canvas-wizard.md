# The Canvas wizard: any projection surface, the frame rate, and what the projectors take

scoobiekw/MagicLumenSynth#591. For whoever walks up to a projection rig with the show computer:
what canvas to draw so the show stays smooth, and how that canvas reaches the projectors or the
wall controller. Smooth first, sharp second: if the computer can't draw the surface at its full
resolution, it draws it smaller and the outputs scale it up.

## At the venue

1. Open the show patch and put its heaviest look on air: what isn't on air doesn't run, so it
   doesn't count (GLOSSARY: On air).
2. In File > Settings, check the **frame rate** the show runs at and the **headroom**, the share
   of a frame the work may take (90 % by default).
3. **File > Canvas wizard…** (also in Edit > Canvas size):
   1. **The surface**: its shape, width to height. A wall 12 m by 4 m is 12:4, which is 3:1;
      its size in px works too.
   2. **What feeds it**: projectors (how many across and down, each one's resolution, and the
      overlap between neighbours in px), or one wall controller or processor input (its px),
      or neither.
   3. **The canvas**. The wizard says:

      - what a frame costs now: the GPU's time and the frame thread's CPU time;
      - the surface's own px in the feed: three 1920 × 1080 projectors blended with 240 px
        overlaps light 5280 × 1080, of which a 3:1 surface is 3240 × 1080;
      - the canvas to set. That is the surface's own px when the computer draws it at the frame
        rate, or else the largest canvas of its shape that it does, which the outputs scale up
        to the surface's px;
      - each canvas of that shape, with the GPU time predicted for it;
      - each Output, and how much it scales the canvas now and at the canvas to set.
4. **Set** the canvas. Run the wizard again: it has now measured at two canvases, so its
   prediction is sharper (see below). Set again if the canvas it gives has changed.

If the wizard says the **CPU** is over the budget, the canvas is not the problem: the frame
thread's own work is longer than a frame at any canvas. It names the frame rate the patch keeps:
set that in File > Settings, or lighten the patch.

## How it decides

A frame is two jobs side by side: the frame thread's CPU work (Python, the modules' per-frame
code, MilkDrop's equations) and the GPU's passes. The frame rate holds while each fits in the
budget, headroom × 1/fps (15 ms at 60 fps and 90 %). The canvas changes only the GPU's share.

The GPU's time is measured as the sum of each module's passes, with timer queries read four
frames late, so measuring never makes the frame thread wait (`live.FrameCost`). One timer round
the whole frame would also count the time the GPU waits for the frame thread to send it work,
which on a patch the CPU holds back is most of the frame. The Outputs' own passes aren't counted:
they draw at their projectors' size, not the canvas's, and while a projector window is still
showing the last frame they wait for the screen's refresh.

GPU time is a part per frame that doesn't depend on the canvas and a part in proportion to the
pixels. Measured at one canvas, the wizard can't tell the two parts apart, so it takes all of it
as per pixel: that overestimates a larger canvas, which errs on the side of keeping frames.
Measured at two canvases or more (it keeps what it measured at each canvas the patch ran at), it
draws the line through them.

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

Scaling up is the cheat: a canvas drawn smaller and scaled up keeps the frame rate and gives up
some sharpness. A canvas larger than the surface's own px costs GPU time for pixels no projector
shows, so the wizard never offers one.

## Measured: the performance instrument patch

`patches/performance_instrument.json`, headless (`tools/frame_profile.py`), on the dev PC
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
  pixel (GLOSSARY: History budget).

## On the show laptop

The show laptop (ROG Zephyrus, RTX 2070 Super Max-Q) has not been measured: these are the dev
PC's numbers at half the GPU's speed (the 2080 Ti reads about twice as fast), and a slower CPU
(a laptop Core i7 against the 5800X3D: guessed at 14–18 ms for the frame thread). Run the wizard
on the laptop itself before the show; it measures there.

| Frame rate | Budget at 90 % | Largest 3:1 canvas (GPU about 4.4 ms per Mpx) | CPU |
|---|---|---|---|
| 60 fps | 15 ms | 2880 × 960 (about 12 ms) | likely over: 14–18 ms |
| 50 fps | 18 ms | 3240 × 1080 (about 15 ms) | likely fits |
| 30 fps | 30 ms | 4320 × 1440 (about 27 ms) | fits |

So, for this patch on the laptop: **3240 × 1080 at 50 fps**, scaled up to the projectors or
the wall controller, is the safe choice; 60 fps needs the patch's per-frame CPU work cut first
(2880 × 960 is then the size), and 30 fps buys 4320 × 1440 for a slower, sharper show.
