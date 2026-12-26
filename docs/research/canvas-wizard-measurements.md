# The Canvas wizard: measurements

What the Canvas wizard's arithmetic (`lumensynth/canvas_wizard.py`) was checked against, and estimates for
the show laptop. How to use the wizard is in [The Canvas wizard](../canvas-wizard.md).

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
