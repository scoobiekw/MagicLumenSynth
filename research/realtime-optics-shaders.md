# Real-time optics in a fragment shader

Research for issue #24 (parent map #21, LumenSynth module architecture). The question: for the
Phase 2 modules **Interference**, **Lens** and **Polarizer**, what is the cheapest physically
grounded way to render them in a fragment shader, roughly what does it cost against the
performance target, and what would a cheaper artistic approximation lose? Also: what is
physically meaningful when the inputs are pictures rather than wavefronts?

Sources are numbered in square brackets and listed at the end. Anything marked **(estimate)**
is arithmetic on stated assumptions, not a measurement. Nothing here has been run on the target
laptop yet.

## Summary

| Module | Cheapest grounded method | Passes | Texture taps per pixel (estimate) | Fits the budget? |
|---|---|---|---|---|
| Interference | Partially coherent two-beam formula; white-light colour from a precomputed spectral LUT | 1 | 1-3 input taps + 1 LUT tap | Easily (well under 10% of the budget) |
| Lens | Sample the exit pupil: N rays per pixel, each displaced by the Seidel transverse ray aberration, gathered from the input; diffraction as a small Gaussian | 1 (+2 for an optional separable diffraction blur) | N = 16 / 32 / 64 (quality setting); distortion alone 1, lateral colour alone 3 | Yes at N=32 by estimate; N=64 plausible; the one module that needs a measurement |
| Polarizer | Polarizer - retarder - analyser transmission (Jones), spectral part from a 1D Michel-Levy LUT over retardance | 1 | 1 input tap + 1 LUT tap; photoelastic stress from a picture 9 + 1 | Easily |

The two performance targets set the **same per-pixel budget**: four modules at 1080p60 and one
module at 4K60 are both about 498 million module-pixels per second (below). So each module is
designed to one per-pixel budget, roughly **300-370 bilinear taps and ~10,000-12,000 FP32 flops
per pixel at peak**, of which perhaps a third is a safe planning figure (estimate).

## 1. The budget on the target laptop

### The GPU

- The RTX 2070 Super Max-Q has 2560 shader cores, a 256-bit GDDR6 bus at 11000 MHz (effective),
  8 GB, and is a Turing part. Notebookcheck lists three TGP variants, 80 / 85 / 90 W, with base
  clocks 930 / 1005 / 1080 MHz and boost clocks 1155 / 1230 / 1290 MHz [1]. ASUS lists the
  Zephyrus Duo 15 GX550LWS with "RTX 2070 SUPER with Max-Q Design, 8GB GDDR6" but gives no
  clocks [2]; which TGP variant the user's machine runs is not confirmed (open question).
  NVIDIA no longer hosts a spec page for this laptop part that I could find, so [1] is a
  secondary source; its figures agree with TechSpot's review of the 80 W part (930 / 1155 MHz)
  as reported in search results, but I could not fetch that page directly.
- Each Turing SM has 64 CUDA cores and four texture units [3, section "Turing TU102 GPU" and
  Appendix A], so 2560 cores is 40 SMs and **160 texture units** (derived).
- NVIDIA's own texel fill-rate figures are texture units times boost clock: the RTX 2080 Ti
  (272 texture units, 1545 MHz boost) is listed at 420.2 GT/s [3, Table 1].
- Memory bandwidth: 256 bit / 8 x 11 Gbps = **352 GB/s** (derived from [1]; Notebookcheck's
  own table shows 384 GB/s in one place, which doesn't match its bus and clock).

### Peak rates (estimate, from the figures above)

| | 80 W base (930 MHz) | 80 W boost (1155 MHz) | 90 W boost (1290 MHz) |
|---|---|---|---|
| Bilinear texel rate (160 x clock) | 149 GT/s | 185 GT/s | 206 GT/s |
| FP32 (2560 x 2 flops/FMA x clock) | 4.8 TFLOPS | 5.9 TFLOPS | 6.6 TFLOPS |
| Memory bandwidth | 352 GB/s | 352 GB/s | 352 GB/s |

### Pixels per second

- 1080p60: 1920 x 1080 x 60 = 124.4 Mpx/s; four modules stacked: **497.7 M module-px/s**.
- 4K60 (UHD): 3840 x 2160 x 60 = **497.7 M module-px/s** for one module.

The two targets are the same load, so **one per-pixel budget covers both**:

| Per module, per pixel (estimate) | 930 MHz | 1155 MHz |
|---|---|---|
| Bilinear taps at peak | 299 | 371 |
| FP32 flops at peak | 9,600 | 11,900 |
| DRAM bytes at peak | 707 | 707 |

**Planning figure (estimate):** peak is never reached. Resolume itself composites, decodes clips
and draws its UI; the laptop drives two screens; gathers with large footprints miss the texture
cache; and a Max-Q part clocks down when hot. Assuming a third of peak is available to the
modules gives **~100 taps and ~3,000 flops per pixel per module**. Treat that as the number to
design against until a prototype measures it. A full-screen pass that reads and writes one
RGBA16F texture costs 16 bytes per pixel of DRAM traffic, so 2-3 passes per module are cheap
in bandwidth terms (~10% of 352 GB/s at four modules x 3 passes, estimate).

### Multi-pass inside one plugin is available

The FFGL SDK's `ffglex::FFGLFBO::Initialise(width, height, internalColorFormat)` takes any
non-compressed `glTexImage2D` internal format [4], so a module can keep its own RGBA16F or
RGBA32F intermediate targets. The existing plugins (`resolume/MoirePattern.cpp`,
`MoireSynth.cpp`) are single-pass.

## 2. What a picture can mean optically

A picture (a Resolume clip, a live input) is **intensity**: RGB values standing for |U|^2 summed
over a broad spectrum. Its optical phase was never recorded. That decides what each module can
do honestly:

- **Lens: fully meaningful.** A picture is a flat, self-luminous, spatially incoherent object.
  Incoherent imaging is linear in intensity: the image is the object's intensity convolved with
  the intensity PSF |h|^2, and the OTF is the normalised autocorrelation of the pupil function
  [5, ch. 6]. So blurring a picture by a lens PSF is exactly what a lens does to a flat
  incoherent scene. Two caveats: a picture has no depth, so defocus is uniform except where
  field curvature makes it depend on field position; and the PSF changes across the field for
  coma, astigmatism and field curvature (shift-variant), which a convolution cannot express.
- **Polarizer: meaningful with one assumption.** Treat the picture as an unpolarised broadband
  source (its RGB as a three-band illuminant) shone through a birefringent sample whose
  retardance and fast-axis angle come from a field: a Pattern phase, a scalar parameter, or
  another picture's luminance. The picture can also *be* the retardance map ("picture as
  thickness of a birefringent film").
- **Interference: meaningful only with a stated phase source.** Superposing two pictures
  "coherently" needs a phase difference that the pictures don't carry. Honest options:
  1. **Picture as optical path difference (OPD).** Luminance x scale = film thickness or surface
     height; fringes are its contour lines, as in an interferogram or Newton's rings. Exact for a
     phase object.
  2. **Picture as amplitude, phase from a carrier.** Amplitude = sqrt(intensity); the phase
     difference comes from a Pattern field (the existing `MoireField.glsl` phases are exactly
     this: `fract(phase)` cycles once per fringe) or a tilt between beams, as in an off-axis
     hologram.
  3. **Picture as the source spectrum.** Its colour sets which wavelengths form white-light
     fringes.

  Adding two pictures with a made-up `cos` term without naming the phase source is not
  physics; it is a palette.

## 3. Interference

### Physics

- Two-beam interference with partial coherence: I = I1 + I2 + 2 sqrt(I1 I2) |gamma12| cos(delta),
  and fringe visibility V = 2 sqrt(I1 I2) |gamma12| / (I1 + I2) [6, ch. 12 "Basics of Coherence
  Theory"; 7, ch. 10]. Visibility is 1 only for equal beams and full coherence.
- Temporal coherence: the coherence length is about lambda^2 / delta-lambda, and |gamma| as a
  function of OPD is the Fourier transform of the source spectrum (Wiener-Khinchin) [6, ch. 7
  and 12]. So the source bandwidth sets how many fringes stay visible away from zero OPD.
- White-light fringes: summing cos(2 pi OPD / lambda) over a broad spectrum gives the Newton
  colour sequence: a white (or black) zero-order fringe, then saturated colours that fade to
  white at a few microns of OPD. The same spectral integral underlies Michel-Levy colours
  (section 5); Sorensen computes it by evaluating the transmission at each wavelength from 360 to
  830 nm, weighting by the CIE 1931 colour-matching functions, then converting XYZ to RGB with
  negative values clipped [8].
- Beat frequency: two wavelengths lambda1, lambda2 give a synthetic wavelength
  Lambda = lambda1 lambda2 / |lambda1 - lambda2|; the fringe envelope repeats every Lambda of OPD.
  Two-wavelength interferometry uses this to read coarse contours of a surface [9].
  Spatially, the beat between two fringe sets is a moire, which Magic Moire Studio already draws.

### Cheapest grounded method

One pass:

1. Get the OPD per pixel: from a Pattern phase (analytic, 0 taps), or from a picture's
   luminance (1 tap).
2. Get the beam intensities I1, I2: constants, or pictures (1 tap each).
3. White-light colour: look up **one LUT tap**, a precomputed 2D texture of interference colour
   indexed by (OPD, source bandwidth), built on the CPU when the parameters change by integrating
   the spectrum against CIE colour-matching functions as in [8]. For monochromatic or
   two-wavelength light, evaluate the formula directly (a few ALU ops; Lambda for the beat).
4. Anti-alias by physics: a pixel integrates the intensity over its area, which multiplies
   fringe visibility by sinc(pi f) where f is fringes per pixel. The derivative is already to hand
   (`lineSD` in `MoireField.glsl` uses `dFdx`/`dFdy` of the phase the same way). Fringes finer
   than a pixel then fade to their mean instead of aliasing into false moire.

Alternative to the LUT: integrate in ALU over 8-16 wavelengths using Wyman, Sloan and Shirley's
analytic fits to the CIE 1931 colour-matching functions, which need only a few Gaussians per
channel and are within the variance of the CIE data itself [10]. Belcour and Barla do the same
integral in closed form for thin films by working with the Fourier transform of the reflectance
and fitting the sensitivity curves with Gaussians, precisely to avoid the spectral aliasing of
three-sample RGB rendering [11]; their method is in a shipping real-time renderer (Unity HDRP)
[11].

**Cost (estimate):** 1 pass, 1-3 taps plus 1 LUT tap, under ~100 ALU ops; the in-ALU spectral
version is ~16 wavelengths x ~20 ops = ~320 flops. Both are a few percent of the per-pixel budget.

### What an artistic approximation loses

The usual shortcut is `cos(k * OPD)` per RGB channel or a cosine palette. It loses:

- **Coherence:** fringes never fade with OPD; there is no visibility parameter with a physical
  meaning.
- **The white-light sequence:** no white or black zero-order fringe, no fading to white at high
  order. Three wavelengths beat against each other indefinitely, which is spectral aliasing [11].
- **Visibility from unequal beams:** V depends on the intensity ratio; a palette ignores it.

## 4. Lens

### Physics

- Third-order (Seidel) aberrations are terms of the wavefront aberration W in normalised pupil
  coordinates (rho, theta) and field height h: spherical W040 rho^4, coma W131 h rho^3 cos(theta),
  astigmatism W222 h^2 rho^2 cos^2(theta), field curvature W220 h^2 rho^2, distortion W311 h^3 rho
  cos(theta); defocus W020 rho^2 is first-order [12, Table II and Eq. 33]. Spherical is the only
  one constant over the field [12, section VII.A]; the sagittal, tangential and Petzval image
  surfaces have curvatures set by W220 and W222 [12, section on field curvature].
- A ray through pupil point (x, y) lands displaced from the ideal image point by the
  **transverse ray aberration**, proportional to the gradient of W: epsilon = -(R/h) dW/dx etc.
  [12, Eq. 29; e.g. coma's comet worked out at Eq. 35 onward].
- Chromatic aberration: the lens's index varies with wavelength, giving a wavelength-dependent
  defocus (axial colour) and magnification (lateral colour) [6, ch. 6]; the piston, tilt and
  focus terms are non-zero for broadband light and become the chromatic aberrations [12, after
  Eq. 31].
- Diffraction: an aberration-free circular pupil images a point as an Airy pattern whose first
  dark ring is at 1.22 lambda N (N = f-number) [6, ch. 10]. In the paraxial case a Gaussian with
  sigma about 0.21 lambda / NA, i.e. about 0.42 lambda N, fits the Airy core [13]. With
  aberrations the PSF is |FT of P exp(i k W)|^2 [5, ch. 6].

### Cheapest grounded method: pupil sampling as a gather

One pass. For each output pixel:

1. Compute its field height h and azimuth (one `length`/`atan`).
2. For each of N pupil samples (rho_i, theta_i), a fixed Vogel/golden-angle spiral [14] rotated
   per pixel by blue noise, evaluate the transverse aberration epsilon_i from the analytic
   gradient of W (defocus + W040 + W131 + W222 + W220, about 20 ALU ops) and **fetch the input at
   the pixel minus epsilon_i**.
3. Chromatic: give each sample its own wavelength (stratified across the spectrum, the "hero
   wavelength" idea of Wilkie et al. [15]) and weight its RGB contribution by that wavelength's
   colour (CIE fit [10] or a small LUT). Axial and lateral colour then come from making the
   defocus and magnification terms depend on lambda, with no extra taps: N taps cover N
   wavelength samples. A Cauchy-style n(lambda) driven by an Abbe-number parameter is enough
   [6, ch. 6].
4. Distortion (W311) is a pure warp of the sample position: free when folded in, 1 tap alone.
5. Diffraction: either jitter each ray by a Gaussian of sigma 0.42 lambda N (free, adds noise), or
   run a separable 2-pass Gaussian afterwards (about 2 x 5-9 taps with bilinear taps, estimate).
   For realistic camera f-numbers the Airy radius is a few microns, i.e. about a pixel or less,
   so the module will need a "diffraction scale" control to make it visible at all.

This one loop gives spherical, coma, astigmatism, field curvature, defocus, axial and lateral
colour together. Field-varying terms cost nothing extra because the displacement is computed per
pixel. It is geometric optics plus a diffraction approximation; it misses the fine ring structure
an aberrated PSF has near focus.

**Gather is an approximation for shift-variant blur.** Exact imaging scatters each source
point's PSF; gathering with the PSF at the *output* pixel's field position is exact when the PSF
is the same everywhere and close when it changes slowly over its own width, which holds for
smooth Seidel terms (my reasoning, not from a source; verify visually at strong coma).

**Cost (estimate):** 1 pass, N taps plus ~30 ALU ops per tap. N = 16 (draft), 32 (default),
64 (high). Against the ~100-tap planning figure, N = 32 fits with headroom and N = 64 probably
fits. The risk is cache behaviour: taps spread over a large blur radius miss the texture cache.
Two mitigations: sample a mip level chosen from blur radius / sqrt(N) so scattered taps read
pre-averaged texels; and keep the footprint bounded by a maximum-blur parameter range. This is the
one module whose cost needs measuring before its spec is fixed.

### Cheaper and more exact special cases

- **Distortion only:** 1 tap. **Lateral colour only:** 3 taps (per-channel magnification) or a
  few spectral taps for a smooth fringe.
- **Field-constant circular blur (defocus, f-number bokeh):** Garcia's circular separable
  convolution uses complex phasor kernels (one component for low quality, two for high) in a
  horizontal and a vertical pass, and shipped in several EA titles [16]. It is cheaper than a
  2D gather for large radii but only does circular, field-constant kernels, so it cannot show
  coma or astigmatism.
- **Exact wave-optics PSF (diffraction + aberration):** compute |FT(P e^{ikW})|^2 [5] once per
  parameter change (a 256^2 FFT, CPU or compute) into a PSF texture, then importance-sample it in
  the gather. Exact only for a field-constant PSF; a few PSFs across the field would be a "high"
  quality setting. A full-frame FFT convolution every frame is possible on GPUs [17] but needs
  ~2 log2(size) passes per axis, poorly matched to a fragment-shader plugin budget (estimate).
- For comparison, a classic game post-process depth of field (GPU Gems 3 ch. 28) used about
  9.6 texture lookups per pixel with quarter-resolution Gaussian blurs [18], i.e. far less than
  a pupil gather, by giving up the PSF shape.

### What an artistic approximation loses

Gaussian blur plus RGB channel offsets:

- **PSF shape:** a defocused lens gives a hard-edged disc, not a Gaussian; spherical
  aberration makes it brighter-edged or brighter-centred on either side of focus; coma gives a
  comet; astigmatism gives line foci that point radially or tangentially depending on focus.
- **Field dependence:** coma and astigmatism grow with h (as h and h^2); field curvature makes
  the corners go soft while the centre stays sharp. A uniform blur has none of this.
- **Spectral continuity:** three RGB offsets show three ghost images instead of a continuous
  fringe ordered by wavelength.

## 5. Polarizer

### Physics

- Between a polarizer and an analyser at angle phi to it, a birefringent sample with retardance
  Gamma (path difference, Gamma = thickness x (n_slow - n_fast)) and fast axis at t to the
  polarizer transmits L = cos^2 phi - sin 2t sin 2(t - phi) sin^2(180 Gamma / lambda) (angle in
  degrees) [8, Eq. 1, after Bloss 1999]. Crossed (phi = 90): L = sin^2 2t sin^2(pi Gamma / lambda)
  [8, Eq. 2]. Without a sample this is Malus's law, I = I0 cos^2 phi [6, ch. 8].
- **Michel-Levy colours:** evaluate L at each visible wavelength, weight by CIE 1931 functions to
  XYZ, convert to RGB and clip negatives [8, Eq. 3-6]. Sorensen's first-principles chart differs
  from older printed charts mostly in second order (greenish white and turquoise rather than
  saturated green) and in a wider pink range, and matches modern microscopes [8].
- **Stress colour (photoelasticity):** retardance is proportional to the principal stress
  difference, Gamma = C d (sigma1 - sigma2) (stress-optic law), and the dark isoclinic fringes
  appear where a principal stress direction lines up with the polarizer [6, ch. 8]. For a 2D
  plate in plane stress, any smooth scalar function phi can serve as an Airy stress function,
  sigma_xx = d2phi/dy2, sigma_yy = d2phi/dx2, sigma_xy = -d2phi/dxdy, and satisfies equilibrium
  automatically [19, ch. 3].

### Cheapest grounded method

The spectral part of L depends only on Gamma; the angles factor out. So:

1. Precompute on the CPU a **1D LUT** S(Gamma) = colour of the integral over lambda of
   sin^2(pi Gamma / lambda) x source spectrum x CIE functions, plus the white W of the source,
   as in [8]. Range ~0-2000 nm (three orders and more).
2. Per pixel: Gamma and t from a field (below), then
   colour = input_rgb x (cos^2 phi W - sin 2t sin 2(t - phi) S(Gamma)) / W.
   That is exact for non-dispersive birefringence and any polarizer/analyser angle.
3. Retardance and axis sources:
   - a scalar: uniform waveplate (0 taps);
   - a Pattern phase or a picture's luminance as thickness (0 or 1 tap);
   - **photoelastic**: treat the scalar field as an Airy stress function. From an analytic Pattern
     the second derivatives are exact; from a picture a 3x3 stencil gives them (9 taps). Then
     sigma1 - sigma2 = sqrt((sigma_xx - sigma_yy)^2 + 4 sigma_xy^2) and the principal angle is
     atan2(2 sigma_xy, sigma_xx - sigma_yy) / 2 (standard Mohr's-circle relations [19]). This
     yields isochromatics and isoclinics that are mechanically consistent.
4. Dispersion of birefringence (anomalous interference colours) breaks the 1D factorisation:
   make the LUT 2D, (Gamma, dispersion), still 1 tap.

The picture-as-illuminant step (input_rgb x per-channel transmission) is a three-band
approximation of a broadband source; the LUT itself is full-spectrum.

**Cost (estimate):** 1 pass, 1 input tap + 1 LUT tap (photoelastic from a picture: 9 + 1),
~30 ALU ops. A few percent of the per-pixel budget. A full Jones-matrix stack (several
retarders) evaluated per wavelength in ALU (16 wavelengths x a few 2x2 complex products) would
still be under ~1,000 flops (estimate).

### What an artistic approximation loses

Mapping retardance to hue:

- **Extinction:** no black where Gamma = 0, and no black isoclinic brushes where the fast axis
  lines up with a polarizer (sin 2t = 0), which is what makes stress patterns readable.
- **The real sequence:** first-order grey, white and yellow, the sensitive-tint magenta at
  ~550 nm, and higher orders fading to pale pink and green. Sorensen shows that even printed
  charts got second-order green wrong [8].
- **The analyser angle:** rotating the analyser smoothly swaps the colours for their
  complements; a hue map has no such control.

## 6. Shared building blocks the modules would reuse

- **A spectral colour LUT builder** (CPU, on parameter change): integrates a spectral function
  against CIE 1931 [8, 10] for Interference (OPD) and Polarizer (retardance). Same code, two
  kernels.
- **Phase fields from `MoireField.glsl`** as an analytic OPD / retardance / Airy-stress source
  with exact derivatives, and its `dFdx`-based anti-aliasing applied as pixel-integration fringe
  fading.
- **Floating-point intermediates** via `FFGLFBO` with RGBA16F [4] for any multi-pass module.

## 7. Open uncertainties

- **Measured throughput.** All budget figures are peak arithmetic on spec-sheet numbers. The
  sustained tap rate for scattered RGBA16F gathers inside Resolume, with two screens and a hot
  Max-Q, is unknown. RGBA16F filtering may not run at the full bilinear rate (unverified). The
  Lens gather should be timed at N = 16/32/64 at 1080p and 4K before the first-module spec fixes
  its quality settings.
- **Which TGP variant** the user's laptop has (80/85/90 W) and whether it holds boost under a
  long set. The planning figure uses the 80 W numbers.
- **What crosses between modules** (#22). Passing OPD, retardance or phase between modules as
  data needs more than 8 bits per channel; if Resolume passes 8-bit textures between effects,
  each module must regenerate its own fields from parameters rather than receive them.
- **Shift-variant gather error** for strong coma/astigmatism is argued, not measured.
- **Gamut:** Michel-Levy and white-light colours exceed sRGB; Sorensen clips negative linear RGB
  to zero [8]. How the modules map out-of-gamut colour (clip, desaturate) is a choice still to
  make.
- **Primary NVIDIA spec for the Max-Q part** was not found; clocks come from Notebookcheck [1].

## Sources

Fetched and read in this session:

1. Notebookcheck, "NVIDIA GeForce RTX 2070 Super Max-Q GPU - Benchmarks and Specs" (spec table
   and TGP variants). https://www.notebookcheck.net/NVIDIA-GeForce-RTX-2070-Super-Max-Q-GPU-Benchmarks-and-Specs.459209.0.html
2. ASUS ROG, "ROG Zephyrus Duo 15 GX550" spec pages (GPU listed, no clocks).
   https://rog.asus.com/us/laptops/rog-zephyrus/rog-zephyrus-duo-15-series/spec (seen via search
   results)
3. NVIDIA, "NVIDIA Turing GPU Architecture" whitepaper (SM contents; Table 1 texel fill-rates;
   Appendix A TU104).
   https://images.nvidia.com/aem-dam/Solutions/design-visualization/technologies/turing-architecture/NVIDIA-Turing-Architecture-Whitepaper.pdf
4. Resolume FFGL SDK, `source/lib/ffglex/FFGLFBO.h` (`Initialise(..., GLint internalColorFormat = GL_RGBA8)`).
   https://github.com/resolume/ffgl/blob/master/source/lib/ffglex/FFGLFBO.h
8. B. E. Sorensen, "A revised Michel-Levy interference colour chart based on first-principles
   calculations", European Journal of Mineralogy 25(1), 5-10, 2013, doi:10.1127/0935-1221/2013/0025-2252
   (open access; Eqs. 1-6). https://www.schweizerbart.de/papers/ejm/detail/25/79535/
10. C. Wyman, P.-P. Sloan, P. Shirley, "Simple Analytic Approximations to the CIE XYZ Color
    Matching Functions", JCGT 2(2), 2013. https://research.nvidia.com/labs/rtr/publication/wyman2013simple/
11. L. Belcour, P. Barla, "A Practical Extension to Microfacet Theory for the Modeling of Varying
    Iridescence", ACM TOG 36(4) (SIGGRAPH 2017), doi:10.1145/3072959.3073620.
    https://belcour.github.io/blog/research/publication/2017/05/01/brdf-thin-film.html
12. J. C. Wyant, K. Creath, "Basic Wavefront Aberration Theory for Optical Metrology", Applied
    Optics and Optical Engineering vol. XI, ch. 1, 1992 (Table II, Eqs. 29-35, field curvature
    section). https://wp.optics.arizona.edu/jcwyant/wp-content/uploads/sites/13/2016/08/03-BasicAberrations_and_Optical_Testing.pdf
16. K. Garcia, "Circular Separable Convolution Depth of Field", SIGGRAPH 2017 Talks,
    doi:10.1145/3084363.3085022.
    https://history.siggraph.org/wp-content/uploads/2022/09/2017-Talks-Garcia_Circular-Separable-Convolution-Depth-of-Field.pdf
18. E. Hammon Jr., "Practical Post-Process Depth of Field", GPU Gems 3, ch. 28, 2007.
    https://developer.nvidia.com/gpugems/gpugems3/part-iv-image-effects/chapter-28-practical-post-process-depth-field

Standard references cited from knowledge, not fetched in this session (chapter-level citations;
check the exact section before quoting):

5. J. W. Goodman, *Introduction to Fourier Optics*, 3rd ed., 2005, ch. 6 (frequency analysis of
   optical imaging systems: coherent and incoherent imaging, OTF, generalised pupil with
   aberrations).
6. E. Hecht, *Optics*, 5th ed., 2017: ch. 6 (aberrations, chromatic aberration), ch. 7
   (superposition, beats, coherence length), ch. 8 (polarization, Malus's law, retarders,
   photoelasticity), ch. 10 (Fraunhofer diffraction, Airy pattern), ch. 12 (coherence theory,
   visibility).
7. M. Born, E. Wolf, *Principles of Optics*, 7th ed., 1999, ch. 10 (interference and diffraction
   with partially coherent light).
9. J. C. Wyant, "Testing aspherics using two-wavelength holography", Applied Optics 10(9),
   2113-2118, 1971.
13. B. Zhang, J. Zerubia, J.-C. Olivo-Marin, "Gaussian approximations of fluorescence microscope
    point-spread function models", Applied Optics 46(10), 1819-1829, 2007.
14. H. Vogel, "A better way to construct the sunflower head", Mathematical Biosciences 44,
    179-189, 1979.
15. A. Wilkie, S. Nawaz, M. Droske, A. Weidlich, J. Hanika, "Hero Wavelength Spectral
    Sampling", Computer Graphics Forum 33(4) (EGSR 2014).
17. K. Moreland, E. Angel, "The FFT on a GPU", Graphics Hardware 2003.
19. S. Timoshenko, J. N. Goodier, *Theory of Elasticity*, 3rd ed., 1970, ch. 3 (two-dimensional
    problems, stress function) and the principal-stress relations.
