# Reusing Stoatworks Labs' lens work

Research for issue #34 (parent map #21). The question: can LumenSynth's **Lens** module reuse
Stoatworks Labs' open-source FFGL lens plugins instead of being written from scratch? Measured
against the method recommended in #24 (`research/realtime-optics-shaders.md` on branch
`research/realtime-optics-shaders`): one gather pass over the exit pupil, each ray displaced by the
Seidel transverse ray aberration, a wavelength per ray for axial and lateral colour, and a
Gaussian approximation of the Airy core for diffraction.

Everything below was read from the repos' own files at the commits listed. No code was built or
run. Line counts and effort figures marked *estimate* are mine.

| Repo | Commit read | Latest release | What it is |
|---|---|---|---|
| [hyacinth](https://github.com/stoatworks-labs/hyacinth) | `2fce194` | v0.1.1 | Depth of field, aperture-shaped bokeh, lens flare, depth estimation, subject tracking |
| [gaffer](https://github.com/stoatworks-labs/gaffer) | `ba40116` | v0.1.6 | Thin-lens depth of field on a depth map, camera shake and focus breathing driven by audio |
| [tilter](https://github.com/stoatworks-labs/tilter) | `00a0d8a` | v0.1.7 | Tilt-shift: a focus band or tilted plane, aperture-shaped disc blur |
| [porthole](https://github.com/stoatworks-labs/porthole) | `8794d0a` | v1.0.7 | Fisheye / defish re-projection between lens projection functions |
| [abomerration](https://github.com/stoatworks-labs/abomerration) | `c2e26eb` | v0.1.9 | Lateral chromatic aberration as a spectral smear, audio-driven |

## Summary

- **Licence.** All five are MIT, with byte-identical `LICENSE` files: "Copyright (c) 2026
  Stoatworks Labs". Reusing code (a port counts) means shipping that notice with our copy. Reusing
  only ideas and equations carries no obligation, though crediting them is good manners.
- **Physics.** None of them implements #24's method. They are **depth-of-field** effects: a
  thin-lens circle of confusion (correct and well derived), shaped by the iris. They have no Seidel
  wavefront, no field-dependent PSF from aberration terms, and no diffraction except as drawn
  starburst sprites. The aberration-like features (hyacinth's Cat Eye, Swirl, Bubble, Onion;
  abomerration's radial fringe) are phenomenological. Each is grounded in a real effect and
  energy-aware, but none is derived from W.
- **Port.** The GLSL is plain `#version 410 core` fragment code held in C++ raw strings, so it
  compiles under moderngl as is. The work is on the host side: the pass graph, buffers and
  uniform setup are C++ written against FFGL. gaffer's gather is one self-contained pass and ports
  in about a day (*estimate*). hyacinth is 21 passes with CPU-side state and is weeks of work
  (*estimate*).
- **Quality.** It is high by any measure. The code is heavily commented with derivations, has
  harnesses with negative controls and mutation tests, and CI is green. All of it is AI-written
  and its authors say plainly what has not been checked: never seen beside a real lens, only
  driven through Resolume's REST API.
- **Recommendation: write our own Lens on #24's method, and adapt specific pieces with
  attribution.** The pieces: gaffer's area-weighted, occlusion-aware gather structure (it turns
  the pupil gather into a depth-aware one if Lens ever takes a depth field) and the polygon
  mapping of the golden-angle spiral; hyacinth's thin-lens CoC, iris signed-distance function and
  energy normalisation; abomerration's per-wavelength weight normalisation and mip-prefilter rule.
  Wholesale reuse would deliver a depth-of-field module, which is a different module from the
  aberration Lens #24 specifies.

## 1. Licence and attribution

**Each repo.** `LICENSE` in all five repos is the standard MIT text, identical across repos (same
MD5), copyright "2026 Stoatworks Labs"
([hyacinth/LICENSE](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/LICENSE),
[gaffer/LICENSE](https://github.com/stoatworks-labs/gaffer/blob/ba40116/LICENSE),
[tilter/LICENSE](https://github.com/stoatworks-labs/tilter/blob/00a0d8a/LICENSE),
[porthole/LICENSE](https://github.com/stoatworks-labs/porthole/blob/8794d0a/LICENSE),
[abomerration/LICENSE](https://github.com/stoatworks-labs/abomerration/blob/c2e26eb/LICENSE)).
GitHub's licence detection also reports MIT for each. Each README ends "MIT. See LICENSE"
(e.g. [hyacinth/README.md](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/README.md),
"License" section). No file found states anything other than MIT for the plugins' own code.

**What MIT requires.** The copyright and permission notice must be "included in all copies or
substantial portions of the Software" (the LICENSE text itself). For us that means:

- A ported shader or function (even a translated one) is a substantial portion. Keep the notice
  in the source file's header comment, and keep the full MIT text in a third-party notices file
  that ships with builds.
- An idea, an equation or an architecture taken without the code needs no notice. Magic Moire
  Studio's own repo has no licence file (`gh repo view` reports `licenseInfo: null`), which does
  not conflict with MIT inbound code.

**Inherited third-party material.** This only matters for what we actually copy.

- Each repo's `ATTRIBUTIONS.md` lists the Resolume FFGL SDK (BSD-3-Clause), GLEW (BSD-3-Clause)
  and libpng as submodule dependencies. gaffer, tilter, porthole and abomerration also vendor the
  OpenFX headers (BSD-3-Clause)
  ([hyacinth/ATTRIBUTIONS.md](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/ATTRIBUTIONS.md),
  [gaffer/ATTRIBUTIONS.md](https://github.com/stoatworks-labs/gaffer/blob/ba40116/ATTRIBUTIONS.md)).
  A shader port takes none of this.
- hyacinth's plugin shape, PassBuffer, Diag and test tooling are adapted from the same author's
  `holofoil` (MIT, same copyright holder) (hyacinth ATTRIBUTIONS.md).
- hyacinth's `kIris` GLSL contains two signed-distance functions credited inline to Inigo
  Quilez ("Inigo Quilez's five-pointed star", "Inigo Quilez's heart",
  [hyacinth/source/Shaders.cpp](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/source/Shaders.cpp)
  around lines 244-266). hyacinth's ATTRIBUTIONS.md does not list them or their licence. We would
  need to check their terms separately before copying those two functions. The star and heart
  apertures are novelty shapes we probably do not need.
- hyacinth's PCG hash follows Jarzynski and Olano (JCGT 2020), a published algorithm (hyacinth
  ATTRIBUTIONS.md).

## 2. Physical fidelity against #24

#24's Lens method has five ingredients: aperture-shaped blur, the Seidel terms (defocus, spherical,
coma, astigmatism, field curvature, distortion) as a transverse ray displacement, per-ray
wavelength for axial and lateral colour, a Gaussian Airy core, and field dependence for free.

| Ingredient (#24) | hyacinth | gaffer | tilter | porthole | abomerration |
|---|---|---|---|---|---|
| Defocus (thin-lens CoC) | Yes, CoC = BlurPx (n - nf), linear in nearness, signed | Yes, same law derived in full, signed | Yes, signed CoC from a focus band or plane | No | No |
| Aperture shape | Polygon with curved blades, ring, star, heart, but **only on highlight sprites**. The main gather is a round disc | Polygon (5-9 blades) or round, **on the whole gather** | Polygon or round, on the whole gather | No | No |
| Spherical aberration | "Bubble": rim-bright or centre-bright disc profile flipping across focus. A zero-mean function of rho^2 standing in for W040; the PSF shape is not derived from W040 | No | No | No | No |
| Coma, astigmatism | No (Cat Eye is mechanical vignetting, not coma) | No | No | No | No |
| Field curvature | "Swirl": discs squeezed radially toward the corners. The comment calls it Petzval curvature, but the scaling (40% at a corner) is set by hand | No | No (tilted focal plane only) | No | No |
| Distortion | No | Focus breathing (a magnification change) only | No | **Yes, exactly**: re-projection between projection functions r = P_k(theta), rectilinear to orthographic | No |
| Axial colour | Yes, crudely: a per-channel CoC offset (`FringeOffset`), 3 channels, **on sprites only** | No | No | No | No |
| Lateral colour | No | No | No | No | **Yes**: N wavelength samples, 380-700 nm, each displaced radially by s r^Falloff, weighted by Gaussian RGB responses (not CIE) and normalised per channel. N=3 gives the classic RGB split |
| Diffraction | Starburst sprites: one line per blade edge, N spikes (even N) or 2N (odd N). Correct topology; profile and length drawn, not computed. No Airy core | No | No | No | No |
| Mechanical vignetting | Yes ("Cat Eye": overlap of two offset circles; light is lost, not renormalised) | No | No | No | No |
| Energy conservation | Yes: a disc carries its point's light within 0.4% per README | Yes: area-over-area weights | **No by design**: highlight weighting "deliberately does NOT conserve the picture's average brightness" | n/a | Yes: per-channel weight normalisation |
| Occlusion (depth-aware) | Yes: front/back split in the gather | Yes: near/same/far layers | Partial | n/a | n/a |

Sources for the table:
- hyacinth: the CoC is `cocOf` in `kScene`; Bubble, Onion, Swirl, Cat Eye and the flipped
  aperture are `profileOf`, `swirlOf` and `irisLight` in `kIris`; axial colour is in the sprite
  vertex shader ("Longitudinal chromatic aberration: each colour comes to focus at its own
  nearness"); spikes are in `kFlareFragment`; the round gather is `kGatherFragment`, with its
  96-point spiral from `Spiral()` in
  [Iris.cpp](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/source/Iris.cpp). All
  shader code is in [source/Shaders.cpp](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/source/Shaders.cpp);
  the pass list is in [source/Shaders.h](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/source/Shaders.h).
  The ghost table is "placed and coloured by eye from photographs of real flares" (Iris.cpp and
  ATTRIBUTIONS.md).
- gaffer: the thin-lens derivation is in
  [source/Lens.h](https://github.com/stoatworks-labs/gaffer/blob/ba40116/source/Lens.h); the gather,
  polygon mapping and layers are in
  [source/Shaders.cpp](https://github.com/stoatworks-labs/gaffer/blob/ba40116/source/Shaders.cpp)
  (lines ~252-528); tap counts of 16/32/64/128 are in `tapsFromParam`,
  [source/Lens.cpp](https://github.com/stoatworks-labs/gaffer/blob/ba40116/source/Lens.cpp).
- tilter: [source/shaders/Bokeh.cpp](https://github.com/stoatworks-labs/tilter/blob/00a0d8a/source/shaders/Bokeh.cpp)
  (single-pass golden-angle gather, polygon by radius scaling, fourth-power luma weighting),
  [source/shaders/CoC.cpp](https://github.com/stoatworks-labs/tilter/blob/00a0d8a/source/shaders/CoC.cpp),
  [docs/NOTES.md](https://github.com/stoatworks-labs/tilter/blob/00a0d8a/docs/NOTES.md).
- porthole: [source/Projection.h](https://github.com/stoatworks-labs/porthole/blob/8794d0a/source/Projection.h)
  (the one-parameter family P_k).
- abomerration: [source/Dispersion.h](https://github.com/stoatworks-labs/abomerration/blob/c2e26eb/source/Dispersion.h),
  `weights()` in [source/Dispersion.cpp](https://github.com/stoatworks-labs/abomerration/blob/c2e26eb/source/Dispersion.cpp)
  (Gaussian responses at 611/549/464 nm, "An approximation of a real observer, not the CIE
  functions"),
  [source/shaders/Disperse.cpp](https://github.com/stoatworks-labs/abomerration/blob/c2e26eb/source/shaders/Disperse.cpp).

**Reading.** The lens physics they model is the thin lens: a CoC that is linear in inverse
depth, which gaffer derives correctly and hyacinth's harness measures to 0.03 px (hyacinth
README). On top of that comes careful energy bookkeeping. #24's Lens is a different model:
aberrations of a lens imaging a *flat* picture, where PSF shape and size vary with field height,
not with depth. The two overlap only on defocus, aperture shape and lateral colour.

Several features are physically motivated but parameterised by hand. hyacinth's Swirl is a fixed
40% corner squeeze, Bubble and Onion are zero-mean disc profiles, the flare ghosts are set by eye,
and abomerration's displacement is linear in a wavelength index rather than a dispersion law such
as Cauchy with an Abbe number. That is a sensible artistic choice for those plugins. It is not
the field-consistent Seidel model #24 calls for, where one W gives coma's comet, astigmatism's
line foci and field curvature together, all growing with h.

**Diffraction.** No repo computes an Airy core or a PSF from the pupil. hyacinth's starburst has
the right topology (blade-edge spikes, N or 2N), and its spike shapes are drawn on, not derived.

## 3. How the shaders are structured, and the port

**Common shape.** Each repo is a C++17 FFGL plugin (most also build as OpenFX) with GLSL 4.10
held in C++ raw string literals. A C++ "canonical" copy of the maths is checked against the GLSL
by a probe harness (for example gaffer Lens.h: "`gftest --probe` measures one against the other").
The GLSL uses `#version 410 core`, `texture`/`textureLod`/`texelFetch` and plain uniforms. It has
no FFGL-specific GLSL except the input-rectangle handling (`MaxUV`, `PictureRect`, half-texel
insets) that Resolume's padded input textures require. moderngl compiles `#version 410 core` on
Windows desktop GL. (*Estimate*: true on the RTX 2070 driver; macOS caps at 4.1, so it fits there
too.)

**Per repo.**

- **gaffer**: one vertex and one fragment shader of about 500 lines
  ([Shaders.cpp](https://github.com/stoatworks-labs/gaffer/blob/ba40116/source/Shaders.cpp), 528
  lines in total). One pass, no buffers ("That is the price of one pass and no buffers").
  Uniforms come from `Lens.cpp` and `Gaffer.cpp`. **Port: about 1 day** (*estimate*): copy the
  fragment shader, replace the input-rectangle fetch with a plain sampler, and compute the
  half-dozen uniforms in Python. The audio, shake and breathing layer (`Rack`, `Rattle`, `Audio`)
  would be dropped, since the host supplies modulation (#21 Notes).
- **tilter**: eight shader files (Depth, CoC, Downsample, Gaussian, Bokeh, Composite, Smooth,
  Vertex) under `source/shaders/`, with a box-downsampled copy chosen by blur radius to stop
  aliasing (tilter NOTES.md). **Port: a few days** (*estimate*), mostly the downsample chain and
  focus-band geometry. Its useful idea for us is the downsample-to-radius anti-aliasing, which
  #24 also suggests as a mip-level choice.
- **hyacinth**: 21 passes (analysis, dark channel, histogram, guided filter, tracker, focus,
  prefilter, highlights, tiles, dilate, gather, sprites, lights, flare, composite;
  [Shaders.h](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/source/Shaders.h)) in a
  1573-line Shaders.cpp, with RGBA16F/RGBA32F work buffers (Hyacinth.cpp around line 348). It also
  carries CPU-side iris geometry, the spiral, the ghost table and a 1152-line plugin class, and
  its sprites are instanced vertex passes with additive blending. **Port of the whole thing:
  2-4 weeks** (*estimate*). The lens part alone (prefilter, tiles, gather, sprites, composite)
  is perhaps a week (*estimate*). Its depth estimation and tracker are out of scope for a Lens
  module.
- **porthole**: one warp shader (273 lines) plus `Projection.cpp`. **Port: under a day**
  (*estimate*). It is only distortion of the radial-mapping kind, which #24's W311 term would also
  give for small amounts.
- **abomerration**: Copy, Edge, Field and Disperse passes. The weights table is computed on the
  CPU and uploaded. **Port: 1-2 days** (*estimate*).

**What a port does not give us.** The host's float fields (#32) and the module seam ("a module
renders once, in the host's GPU pipeline, tested at its own seam", #21 Notes) mean the C++
harnesses do not come across. Their checks (thin-lens radius, energy, occlusion, byte-exact
passthrough) would have to be rewritten as pytest checks against our moderngl pipeline. The
ideas transfer; the test code does not.

## 4. Code quality and tests

- **Authorship.** The GitHub account is a personal account whose bio says the author is an AV
  technician building tools "mostly with the help of Claude AI" (`gh api users/stoatworks-labs`).
  Each README opens with an "AI-assisted project" banner: "created with Claude (Anthropic),
  directed and reviewed by a human author" (hyacinth and gaffer README.md, line 3). In the last
  100 commits, 14/14 (hyacinth), 52/53 (gaffer), 66/68 (tilter), 89/98 (porthole) and 70/78
  (abomerration) carry a Claude co-author trailer, counted via the GitHub commits API. The repos
  are young: created August to November 2026, with 0-2 stars each.
- **Comments.** These are unusually thorough and derivation-first. gaffer's Lens.h derives the
  CoC law in full, and abomerration's Disperse.cpp justifies its 2d prefilter width with measured
  ripple figures. Comments record defects found by measurement (tilter NOTES.md: "Three real
  defects, all found by measurement, all fixed").
- **Tests.** Each repo has a large C++ harness: hytest 137 KB, gftest 68 KB, tiltest 61 KB,
  phtest 51 KB, abomtest 93 KB under `tools/*/main.cpp`. Each also has a `tools/verify.sh` and a
  `sweep.py`. hyacinth claims "17 negative controls and 23 one-character mutants" (README), backed
  by the `Hook` bits in Shaders.h, each a deliberately wrong model a check must catch.
- **CI.** hyacinth, gaffer, porthole and abomerration have `ci.yml` workflows whose latest runs
  succeeded (`gh run list`). tilter has no `ci.yml`, only deploy and release workflows.
  hyacinth's CI runs only the offline (no-GL) checks and a `glslc` compile; the pixel checks run
  locally in `verify.sh` ([hyacinth ci.yml](https://github.com/stoatworks-labs/hyacinth/blob/2fce194/.github/workflows/ci.yml),
  header comment).
- **Stated limits.** hyacinth README: not yet "seen by eye beside a real lens's picture"; in
  Resolume it has only been driven through the REST API. gaffer README: "never watched in a
  show". These are honest disclaimers. They also mean the physical claims are checked against
  the authors' own independent C++ model, not against real optics.

## 5. Recommendation

**Write our own Lens on #24's method; adapt pieces with attribution where they save time.**

Why not reuse wholesale: none of the repos models the Seidel aberrations, and #24's Lens exists
to show exactly that (comet, line foci, field-dependent softness, continuous colour fringe). The
nearest candidate, gaffer, is a depth-of-field gather. Its per-pixel CoC comes from a depth map,
whereas #24's displacement comes from dW/dx at the pixel's field height. The two loops have the
same skeleton (golden-angle spiral, area-weighted taps, one pass) but compute different things.

What to adapt (MIT notice in the file header and in a third-party notices file):

1. **gaffer's gather skeleton**: area-over-area weights, stratified inner and outer taps, and the
   odd-blade-count flip ("Evaluated at ang + pi, not at ang"). This is a good starting point for
   #24's loop, with the per-tap offset replaced by the Seidel transverse aberration. If LumenSynth
   later feeds Lens a depth field, gaffer's near/same/far layering is the tested way to add
   occlusion.
2. **hyacinth's `shapeSd`** (polygon with blade curvature) and its energy normalisation by
   aperture area (`Iris.cpp`), for the pupil's shape. #24's pupil samples can be mapped onto it.
3. **abomerration's per-channel weight normalisation and its mip-prefilter rule** (lod from twice
   the sample spacing), for #24's per-ray wavelengths and its "sample a mip level chosen from
   blur radius / sqrt(N)" mitigation. We would replace its Gaussian RGB responses with the CIE
   fit or LUT #24 already names.
4. Optionally, **porthole's P_k projection family** if a Lens "projection" control is wanted
   beyond W311 distortion.

Not worth adapting for Lens: hyacinth's depth estimators, tracker and flare. Flare could be its
own module later.

## 6. Open uncertainties

- **Inigo Quilez's SDFs in hyacinth.** Their licence is not stated in hyacinth's ATTRIBUTIONS.md.
  Copying `sdStar5` or `sdHeart` needs a separate check; avoiding them is simpler.
- **Gaffer's cost at our budget.** Gaffer's 32-tap "Good" gather is the same order as #24's
  N=32. Nobody has timed it on the RTX 2070 Max-Q, and our version adds about 20 ALU ops per tap
  for the Seidel gradient (#24). The measurement #24 asks for still stands.
- **How faithful the repos are.** I read the code and did not run it. The fidelity claims above
  come from the code and comments, plus the repos' own harness descriptions; none was verified.
- **Physics with a depth field.** If Lens is ever fed a depth field, the physically right model
  combines both: a CoC from depth and aberrations from field height. Neither the repos nor #24
  address how the two compose (for example, W020 per pixel from depth). That is a design
  question for the Lens spec.
- **Stability.** Repos this young and fast-moving (commits daily through December 2026) may
  restructure. Pin to a commit when adapting and record it in the notice.

## Sources

- Stoatworks Labs repos, at the commits listed in the first table:
  https://github.com/stoatworks-labs/hyacinth, https://github.com/stoatworks-labs/gaffer,
  https://github.com/stoatworks-labs/tilter, https://github.com/stoatworks-labs/porthole,
  https://github.com/stoatworks-labs/abomerration. Files cited inline.
- Account bio: `gh api users/stoatworks-labs` (December 2026).
- MIT License text: each repo's `LICENSE`; https://opensource.org/license/mit.
- #24 research: `research/realtime-optics-shaders.md` on branch `research/realtime-optics-shaders`
  of this repo, section 4 "Lens".
- #21 map notes (host, module seam, modulation from the host) and #32 (float fields in our own
  host).
