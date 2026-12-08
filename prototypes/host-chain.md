# Prototype: two modules chained in the host (#25)

**Throwaway.** Code is in `host/` on branch `prototype/25-host-chain`; it does not merge to main.

## Question

Does the decided host architecture (Python + moderngl frame loop (#36), every wire one RGBA32F texture with a kind tag (#26)) hold 60 fps for **four modules at 1920×1080** and **one module at 3840×2160** on the target laptop (RTX 2070 Super Max-Q)?

## Verdict

**Yes, measured on the laptop (plugged in), with a wide margin.**

- **On the Zephyrus** (RTX 2070 Super Max-Q, mains power): the four-module chain at 1080p takes **1.18 ms per frame** (847 fps), the full chain plus Spout at 4K **4.83 ms** (207 fps), Pattern alone at 4K 1.35 ms and Interference alone at 4K 1.14 ms. Paced at 60 fps for 20 s, only the first frame (76 ms, setup) was late at both sizes. See "Results (RTX 2070 Super Max-Q laptop)".
- **Battery is not a use case.** The laptop throttles hard on battery, so it was not measured; shows run plugged in.
- The first session ran on a desktop: RTX 2080 Ti (260 W limit), Ryzen 7 5800X3D, mains power. The bullets below and sections 1–5 are from that desktop.
- **Four modules at 1080p** (Pattern, Pattern, Interference, Spout Out; RGBA32F): **0.91 ms per frame** unthrottled (1096 fps). That uses 5% of the 16.7 ms budget.
- **4K:** the whole four-module chain takes **3.35 ms per frame** (298 fps). One module alone: Pattern 1.06 ms, Interference 0.63 ms.
- **Python is not the bottleneck.** The frame loop's CPU cost is **0.07 ms for four modules**, about **18 µs per module**, and stays linear up to 32 modules (0.57 ms). Spout's `sendTexture` adds 0.21 ms of CPU time. Revisiting #36 to make the frame loop native is not needed.
- **RGBA32F costs 2–2.3× RGBA16F, because the work is memory-bandwidth bound.** It still fits the budget. Revisiting #26 to drop to 16F is not needed. The cheap saving is not writing outputs nobody reads (see Findings).
- **The laptop beat the estimate.** Before it was measured, scaling the desktop by memory bandwidth (352 vs 616 GB/s, ×1.75) and allowing up to 3× for clocks predicted 6–10 ms for the 4K chain and 1.6–2.7 ms at 1080p. The laptop is only 1.3–1.45× slower than the desktop on the chain (1.8× on Interference alone at 4K).

## What was built

| Piece | File | Notes |
|---|---|---|
| Graph runner | `host/graph.py` | Wires are float textures (`f4` or `f2`) at one canvas size, each with a kind. A module is a manifest plus one GLSL pass writing all its outputs (MRT), drawn as one full-screen triangle. Uniform locations are cached and inputs bound per frame, with `plug_`, `kind_` and `pair_` uniforms per input port. |
| Pattern | `host/modules.py` | Includes `resolume/MoireField.glsl` unchanged; `main()` is ported from `MoirePattern.frag`. Spacing is relative to the canvas's long side (#26). Outputs Picture, Phase (R,G pair in unwrapped cycles; B amplitude; A coverage) and Coordinates. Optional Coordinates input. Lines, circles and the square grid are wired up; all 17 are in the included GLSL. |
| Interference | `host/modules.py`, `host/spectral.py` | Inputs Beam A, Beam B, Path, read per kind as in #28. δ = A − B + Path (nm per cycle 550). Unplugged Path gives tilt fringes. Light is White (Planck, 5200 K) or Laser. The 1-D spectral table (4096 texels over 0–8000 nm) comes from the Wyman–Sloan–Shirley CIE fits and is rebuilt only when the Light changes. Also: the sinc(π f) pixel fade, crossed-grating products when both beams carry a G phase, and out-of-range colours desaturated towards grey at constant luminance. Outputs Picture and Phase. |
| Spout Out | `host/modules.py` | Clips to 0..1, encodes sRGB, straight alpha (the convention is #37's), RGBA8, then calls SpoutGL 0.1.2 `sendTexture`. |
| Live run | `python -m host` | The chain is two Patterns (circles, lines) → Interference (Beam A, Beam B) → Spout Out "LumenSynth prototype". |
| Spout proof | `python -m host.spout_check out.png` | Receives in a separate process. |
| Bench | `python -m host.bench` | Everything below; writes `prototypes/host-chain/results-<machine>.json`. |

Proof: `prototypes/host-chain/spout-received.png` is a frame received over Spout by a separate process (1920×1080). The previews are White light (`preview-white.png`), Laser 550 nm (`preview-laser.png`), and two square grids, where crossed fringes multiply (`preview-grids-white.png`).

## Method

- Windows 11, Python 3.12.10, moderngl 5.13.0, a standalone GL 3.3 core context on the NVIDIA driver (617.42); `gl_renderer` is checked in the JSON. No window and no vsync: the loop is unthrottled except in the paced run.
- **Serial** (400 frames after a 60-frame warm-up): each frame is timed as `t0` → `graph.run()` → `t1` → `ctx.finish()` → `t2`. The queue is empty at `t0`, so **submit** = `t1 − t0` is the CPU cost of the Python frame loop plus the driver, with no GPU wait. **Wait** = `t2 − t1`, and **wall** = both. (`time.thread_time` has 15.6 ms resolution on Windows, so it reads 0 and isn't used.)
- **Pipelined:** 800 frames back to back with no finish, total time / 800. CPU and GPU overlap, so this is the sustained frame time.
- **GPU:** a `GL_TIME_ELAPSED` query around each module, in a separate run with a finish after every frame; the median is reported. The sum is less than the pipelined time because of gaps between passes.
- **Spout:** the `sendTexture` call alone, with a finish before it. Reported: CPU time of the call, a GPU query around it, and wall time to finish.
- **Paced:** the chain plus Spout at exactly 60 fps for 20 s (sleep then spin, `timeBeginPeriod(1)`, finish every frame). Reported: intervals between frame starts and frames later than 1.5 periods.
- `nvidia-smi` is sampled in the middle of each pipelined run.

## Results (RTX 2080 Ti desktop)

Raw data: `prototypes/host-chain/results-rtx2080ti-desktop.json`. Power: desktop on mains. GPU under load: 1890 MHz graphics, 7000 MHz memory, 157–211 W of 260 W, P0. Idle: 1350 MHz.

### 1. Four modules at 1920×1080 (target 60 fps)

| Wires | Pipelined | Serial wall (median / p99) | Submit (CPU) | GPU per module (Pattern, Pattern, Interference, Spout Out) |
|---|---|---|---|---|
| RGBA32F | **0.91 ms (1096 fps)** | 1.10 / 2.28 ms | 0.43 ms | 0.19, 0.18, 0.23, 0.08 = 0.68 ms |
| RGBA16F | 0.46 ms (2153 fps) | 0.64 / 2.05 ms | 0.42 ms | 0.09, 0.09, 0.07, 0.06 = 0.31 ms |
| RGBA32F, no Spout send | 0.81 ms | 0.84 / 2.16 ms | 0.07 ms | 0.64 ms |

Deeper stacks (RGBA32F, two Patterns followed by a chain of Interferences): 8 modules take 2.41 ms, 16 take 4.95 ms and 32 take 9.65 ms (104 fps). Each extra Interference costs 0.25 ms of GPU time. At about 0.3 ms per module, the desktop could run roughly 50 modules at 1080p60.

### 2. 3840×2160 (target 60 fps)

| Graph | Wires | Pipelined | GPU sum |
|---|---|---|---|
| Pattern alone | RGBA32F | **1.06 ms (941 fps)** | 0.71 ms |
| Interference alone (Path unplugged) | RGBA32F | **0.63 ms (1587 fps)** | 0.50 ms |
| Interference alone | RGBA16F | 0.31 ms | 0.23 ms |
| Full chain (4 modules) + Spout | RGBA32F | **3.35 ms (298 fps)** | 2.60 ms (Pattern 0.72, 0.74, Interference 0.90, Spout Out 0.25) |
| Full chain + Spout | RGBA16F | 1.48 ms (674 fps) | 1.10 ms |
| 8 modules | RGBA32F | 9.36 ms (107 fps) | 7.38 ms |

### 3. RGBA32F vs RGBA16F

| | 32F | 16F | Ratio |
|---|---|---|---|
| Chain at 1080p, pipelined | 0.91 ms | 0.46 ms | 2.0× |
| Chain at 4K, pipelined | 3.35 ms | 1.48 ms | 2.3× |
| Interference at 4K, GPU | 0.90 ms (2 wires in, 2 out) | 0.25 ms | 3.6× |

At 4K every RGBA32F wire is 133 MB. In the chain, Interference reads two and writes two (531 MB) in 0.90 ms, which is about 590 GB/s against the 2080 Ti's 616 GB/s peak. Each Pattern writes three (398 MB) in 0.72 ms. **The passes are bound by memory bandwidth, not by arithmetic,** so 32F wires cost what their bytes cost.

### 4. Python per-frame overhead

| Graph | Submit, median (CPU, no GPU wait) |
|---|---|
| 1 module | 0.027–0.031 ms |
| 4 modules, no Spout | **0.069–0.072 ms** |
| 8 / 16 / 32 modules | 0.16 / 0.29 / 0.57 ms (about 18 µs per module) |
| 4 modules + Spout send | 0.43 ms (the send's own CPU cost is 0.21 ms; the rest is the driver flush it triggers) |

Paced at 60 fps for 20 s (RGBA32F, with Spout): **all but one of 1197 frame intervals were on time** (median and p99 16.667 ms) at both 1080p and 4K. The one late frame was the first, which takes 63–74 ms (Spout sender creation and shader setup, before any warm-up). Busy time per paced frame was 3.7 ms median, against 1.1 ms unthrottled. This is probably the GPU dropping clocks between frames at low load; it was not confirmed.

### 5. Spout send cost

`sendTexture` of the RGBA8 frame: **0.21 ms CPU, 0.11 ms GPU, 0.24 ms wall** (median; p99 1.6 ms), the same at 1080p and 4K. Most of it is fixed per call (interop lock and flush), not per pixel. The Spout Out pass itself (32F → sRGB RGBA8) takes 0.08 ms of GPU time at 1080p and 0.25 ms at 4K.

## Results (RTX 2070 Super Max-Q laptop)

Raw data: `prototypes/host-chain/results-zephyrus-ac.json`. ROG Zephyrus, Intel Core (family 6 model 165), NVIDIA driver 621.24, on mains power (78% charge). Same bench, same method. GPU under load: 1335–1845 MHz graphics, 5500 MHz memory, 47–93 W, 84–86 °C; it was already at 80 °C idle, so some cases may have been slightly heat-limited.

| Case | Wires | Laptop, pipelined | Desktop, pipelined | Laptop ÷ desktop |
|---|---|---|---|---|
| Chain at 1080p (4 modules + Spout) | RGBA32F | **1.18 ms (847 fps)** | 0.91 ms | 1.30× |
| Chain at 1080p | RGBA16F | 0.61 ms | 0.46 ms | 1.33× |
| Chain at 1080p, no Spout send | RGBA32F | 1.09 ms | 0.81 ms | 1.35× |
| Pattern alone at 4K | RGBA32F | **1.35 ms (740 fps)** | 1.06 ms | 1.28× |
| Interference alone at 4K | RGBA32F | **1.14 ms (875 fps)** | 0.63 ms | 1.81× |
| Interference alone at 4K | RGBA16F | 0.62 ms | 0.31 ms | 2.0× |
| Chain at 4K (4 modules + Spout) | RGBA32F | **4.83 ms (207 fps)** | 3.35 ms | 1.44× |
| Chain at 4K | RGBA16F | 2.41 ms | 1.48 ms | 1.63× |
| 8 modules at 1080p | RGBA32F | 3.42 ms | 2.41 ms | 1.42× |
| 16 modules at 1080p | RGBA32F | 7.06 ms | 4.95 ms | 1.43× |
| 32 modules at 1080p | RGBA32F | 13.55 ms (74 fps) | 9.65 ms | 1.40× |
| 8 modules at 4K | RGBA32F | 14.52 ms (69 fps) | 9.36 ms | 1.55× |

- **GPU per module at 1080p (32F chain):** Pattern 0.29, Pattern 0.28, Interference 0.40, Spout Out 0.12 = 1.09 ms. At 4K: 1.35, 1.35, 1.56, 0.44 = 4.71 ms. Each extra Interference costs about 0.44 ms at 1080p, so the laptop could run roughly 35 modules at 1080p60 and about 8 at 4K60.
- **32F vs 16F:** 1.9× for the 1080p chain, 2.0× for the 4K chain, 1.8× for Interference at 4K. Still bandwidth bound.
- **Python overhead:** submit is 0.135 ms for four modules without Spout (about twice the desktop's 0.07 ms) and 0.24 / 0.37 / 0.92 ms for 8 / 16 / 32 modules. Spout's `sendTexture`: 0.31 ms CPU, 0.17 ms GPU at 1080p.
- **Paced at 60 fps for 20 s** (RGBA32F, with Spout): 1 late interval of 1198 at both 1080p and 4K, the first frame (76 ms). Busy time per frame was 2.1 ms median at 1080p and 6.3 ms at 4K (p99 2.4 / 7.3 ms).

## Findings for the contract and spec

1. **Wire bandwidth matters more than the shaders.** Pattern writes three RGBA32F outputs every frame although the chain reads only Phase; about two thirds of its cost is outputs nobody reads. The host should not render unconnected outputs, for example by compiling a variant per connected-output set, since MRT can't skip an attachment. That alone takes about 0.9 ms off the 4K chain here and more on the laptop.
2. **Phase G "unused by 1-D patterns" (#26) cannot be seen from the texture.** Interference needs to know whether both beams carry a pair, to multiply crossed fringes. The prototype passes a `pair` flag as wire metadata from the host. The contract needs this, or another convention: a per-wire flag next to the kind, or G = NaN when unused.
3. **"No per-module Python" (#26) needs host services.** Interference's spectral table is built on the CPU (numpy, 4096 × 401) and is rebuilt only when the Light changes. Spout Out's send is host code. Both fit as host services or host modules, but the manifest needs a way to ask for a "spectral table for this Light".
4. **Table lookups must clamp and address texel centres.** A bug found here: with the default REPEAT wrap, δ ≈ 0 blended in the far end of the table and drew bright seams along the zero-order fringe. The shared table builder (#27) should specify clamp-to-edge plus texel-centre addressing.
5. **Spec gap:** with crossed gratings (pair), #28 doesn't say which component the Path adds to. The prototype adds it to R only.
6. **First-frame hitch of 60–270 ms** (shader link, Spout sender creation). A real host should warm modules up off-air before they are patched in.
7. **Optimus:** on a laptop, a standalone GL context may land on the integrated GPU. The bench prints `gl_renderer`. If it isn't NVIDIA, set `python.exe` to "High performance" in Windows Graphics settings, and Spout receivers should be on the same GPU.

## Rerunning the bench

```powershell
git fetch origin; git checkout prototype/25-host-chain
py -3.12 -m venv .venv; .venv\Scripts\python.exe -m pip install numpy pillow moderngl glcontext glfw SpoutGL
.venv\Scripts\python.exe -m host.bench --out prototypes/host-chain/results-<machine>.json
```

Run it plugged in. It takes about 3 minutes and prints a line per case. The targets are met if the pipelined time for `g_chain 1920x1080 RGBA32F` and for `g_pattern` / `g_interference 3840x2160 RGBA32F` stays under 16.7 ms, and the paced 60 fps runs report no late frames after the first.

If the checkout's path is long, importing SpoutGL fails with "The filename or extension is too long". Map the checkout to a drive letter (`subst M: <checkout>`) and run it from there.
