# Polarizer: spec

Status: **proposed** (2026-12-10), answering Polarizer and its spec (#20). Polarizer is the
second optical module after Interference (decided in First module and its spec, #9). Terms are
in `GLOSSARY.md`; the module contract is What a module is (#7); the method is from Real-time
optics in a fragment shader (#5).

## What it models

Light shining through a **polarizer**, then a **sample** that is birefringent (a retarder, such as
stressed plastic, cellophane, a crystal), then an **analyser**: the classic crossed-polarizers
setup, and the hardware Polarizing Filters module (#1) in software.

For a sample of retardance Γ (path difference between its fast and slow rays, nm) with its fast
axis at θ, a polarizer at P and an analyser at A, the transmitted fraction at wavenumber σ = 1/λ
is (Sorensen 2013, #5):

    L(σ) = cos²φ − sin 2t · sin 2(t − φ) · sin²(π Γ σ)          t = θ − P,  φ = A − P

- Crossed (φ = 90°): L = sin² 2t · sin²(πΓσ). Black where the fast axis lines up with either
  polarizer (the isoclinic "brushes"), brightest at 45°.
- Parallel (φ = 0): L = 1 − sin² 2t · sin²(πΓσ), the complement of crossed.
- No sample (Γ = 0): Malus's law, L = cos²φ.

**Colour.** The angles factor out, so the colour depends on Γ alone. Summed over the Light's
spectrum (lines or samples k with linear Rec.709 colours c_k, as `spectral.py` has them):

    S(Γ) = Σ c_k sin²(π Γ σ_k) = (W − T(Γ)) / 2

W is the Light's own white T(0), and T is the interference colour **Interference already builds**
(the Light service's table). So Polarizer needs no new table and no new host code for colour: it
reads the same table as Interference, with path difference δ = Γ. White light at 45° between
crossed polarizers gives the Michel-Lévy chart. With the host's 5200 K Stage white, `spectral.py`
gives: 100 nm grey, 200 nm white, 300 nm pale yellow, 450 nm orange, 530-560 nm magenta (the
"sensitive tint"), 600 nm blue, 800 nm yellow-green, 1100 nm purple, 1500 nm red. From about
3000 nm the orders wash out to half the light's luminance.

The transmitted light is the incoming light times a per-channel transmittance:

    out = I₀ ⊙ ( cos²φ − sin 2t · sin 2(t − φ) · τ(Γ) ),   τ(Γ) = S(Γ) ⊘ W, per channel, clamped 0..1

so a picture shining through takes the sample's colours without being tinted by the Light's own
white.

**Extinction.** Real polarizers leak. With extinction ratio ε (the fraction crossed polarizers
pass), the transmission becomes ε + (1 − 2ε)·L: crossed polarizers are never quite black.

**Pixel integration.** Where the retardance changes faster than about one order per pixel
(steep wedges, sharp stress), the sin² term fades to its mean (1/2) by sinc(π f), f = orders per
pixel from the derivative of Γ/λ₀, as Interference fades its fringes. No aliasing, and high
orders in Laser light go grey instead of moiré.

**Not in v1.**
- Dispersion of birefringence (Γ varying with wavelength, anomalous "Berlin blue"): it needs a 2-D
  table over (Γ, dispersion). Left for later.
- Stacking retarders: two samples with different fast axes don't add; that needs Jones matrices
  per pixel. A second Polarizer reads the first's Polarization output as its own sample instead.
- Circular polarizers (quarter-wave plates): a later choice of polarizer type.

## Inputs (`illumination`, `sample`)

The Light input's id is `illumination` (shown as Light): `light` is the Light choice's.


| Input | Picture | Phase | Polarization | Coordinates | Unplugged |
|---|---|---|---|---|---|
| **Light** | the light shining through, I₀ per channel (a camera, a Pattern) | standard picture reading | standard picture reading | standard picture reading | uniform: the Light's white W (a light box) |
| **Sample** | see Reading | see Reading | R × nm per wave = Γ; G = fast axis (turns) | see Reading | a uniform plate: Retardance, Fast axis, plus Wedge |

**Reading** (a choice) says what the Sample's non-Polarization kinds mean:

- **Thickness** (default): the sample's retardance follows the field. A Picture's luminance ×
  Retardance scale, a Phase's first phase (cycles) × nm per wave, a Coordinates' distance from
  the centre × Retardance scale (concentric rings). The fast axis is the Fast axis parameter.
- **Stress**: the field is an **Airy stress function** φ (scalar reading). Its second derivatives
  are the stresses, σxx = ∂²φ/∂y², σyy = ∂²φ/∂x², τxy = −∂²φ/∂x∂y (3 × 3 taps). By the
  stress-optic law the retardance is Stress scale × (σ₁ − σ₂) = Stress scale × √((σxx − σyy)² +
  4τxy²), and the fast axis is the principal direction, ½ atan2(2τxy, σxx − σyy). This gives
  isochromatics and isoclinics that agree with each other, as in photoelasticity, from any
  Pattern, picture or tracked shape.

**Retardance** (the parameter) always adds to Γ along whatever fast axis is in use. **Wedge** adds
a retardance ramp across the canvas, as a quartz wedge does: unplugged, it draws the
Michel-Lévy chart. Coverage 0 on the Sample means no sample there: just the two polarizers.

## Outputs (`picture`, `polarization`)

- **Picture** (main): linear, premultiplied; alpha is the Light's coverage.
- **Polarization**: the sample as it was used, R = Γ / nm per wave (waves), G = fast axis
  (turns, 0..½: an axis repeats every half turn), alpha = the Sample's coverage (1 where the parameters make the sample). Another
  Polarizer reads it as its sample: a second analyser on the same stress, or the stress into
  Interference's Path (its standard scalar reading is the retardance).

## Light

The same **Light** group as Interference, through the same Light service: Laser, Two lines,
Band, White, with White's Temperature following the host's **Stage white** unless the instance
overrides it. Laser shows the sample's fringes in one colour, all orders sharp; White gives the
Michel-Lévy colours. Coherence doesn't apply (the two rays come from the same beam).

## Parameters

All floats glide.

| Group | ID | Parameter | Unit | Range | Default | Curve | Field-driven |
|---|---|---|---|---|---|---|---|
| Light | `light` | Light | choice | Laser / Two lines / Band / White | White | – | – |
| Light | `wavelength` | Wavelength | nm | 380–750 | 550 | linear | – |
| Light | `wavelength_2` | Wavelength 2 | nm | 380–750 | 600 | linear | – |
| Light | `bandwidth` | Bandwidth | nm | 1–300 | 40 | log | – |
| Light | `temperature` | Temperature (follows Stage white) | K | 1800–10000 | 5200 | linear | – |
| Polarizers | `polarizer_angle` | Polarizer | deg | 0–180 | 0 | linear | ✓ |
| Polarizers | `analyser_angle` | Analyser (from the polarizer: 90 crossed, 0 parallel) | deg | 0–180 | 90 | linear | ✓ |
| Polarizers | `spin` | Spin (rate: turns both polarizers) | deg/s | ±360 | 0 | linear | – |
| Polarizers | `extinction` | Extinction (what crossed polarizers leak) | – | 0.0001–0.1 | 0.001 | log | – |
| Sample | `reading` | Reading | choice | Thickness / Stress | Thickness | – | – |
| Sample | `retardance` | Retardance (adds) | nm | 0–5000 | 0 | linear | ✓ |
| Sample | `fast_axis` | Fast axis (Thickness, unplugged) | deg | 0–180 | 45 | linear | ✓ |
| Sample | `wedge` | Wedge (retardance across the long side) | nm | 0–5000 | 0 | linear | – |
| Sample | `wedge_angle` | Wedge angle | deg | 0–360 | 0 | linear | – |
| Sample | `retardance_scale` | Retardance scale (Thickness: at full luminance) | nm | 0–5000 | 1000 | linear | – |
| Sample | `stress_scale` | Stress scale (Stress: nm per unit stress) | nm | 10–20000 | 2000 | log | – |
| Sample | `nm_per_wave` | nm per wave (Phase and Polarization ↔ nm) | nm | 50–5000 | 550 | log | – |
| Output | `exposure` | Exposure | stops | ±4 | 0 | linear | – |

The defaults show something at once: White light, crossed polarizers, and a Pattern plugged into
Sample gives Michel-Lévy colours of the pattern's luminance. With nothing plugged in it's a dark
field (crossed, Γ = 0) until Retardance or Wedge is raised. Polarizer and Analyser are field-driven so a camera's
picture or an LFO can turn them per pixel.

## Colours outside the display range

As Interference: desaturate towards white, keeping hue and luminance. The S(Γ) colours go
slightly negative in places (for example 450-600 nm under 5200 K), so this matters here too.

## Cost

One pass. Thickness: 2 input taps + 1 table tap. Stress: 9 Sample taps (the 3 × 3 Hessian) + 1
Light tap + 1 table tap. Both are a few percent of the per-pixel budget (#5: about 100 taps and
3k flops per module). No quality setting.

## Code shared with Interference

Reading the Light table (reconstructing T from its envelope and carrier, clamp-to-edge,
texel-centre lookups) moves out of `interference.frag` into GLSL the Light service supplies, so
both modules read the table one way. That is the code-sharing rule of How modules share code
without breaking Magic Moire (#8). Interference's output must stay identical (its golden tests).

## Tests (physics checks)

Rendered offscreen at small sizes with moderngl and compared with a numpy reference built from
`spectral.py`:

1. No sample, polarizer and analyser at φ: transmission cos²φ (Malus), for any Light.
2. Crossed, no sample: the extinction ε; parallel: 1 − ε.
3. Laser, crossed, fast axis at 45°: L = sin²(πΓ/λ). Dark at Γ = λ, full at Γ = λ/2.
4. Crossed, fast axis along the polarizer or the analyser: dark whatever Γ (the isoclinics).
5. Crossed and parallel at the same Γ and axis sum to the Light (the complement swap).
6. White, crossed, 45°: the colours match S(Γ) from `spectral.py` at 100, 200, 300, 450, 550,
   800, 1100, 1500 nm, and wash to W/2 by 5000 nm.
7. Wedge alone: Γ rises linearly across the canvas at Wedge angle; the colour at each point is
   test 6's.
8. Stress with φ = a x² + b y²: uniform Γ = Stress scale × 2|a − b|, fast axis 0° or 90°; with
   φ = x y (τxy = −1): Γ = Stress scale × 2 and the axis at 135° (−45°).
9. Thickness from a Phase wire: Γ = phase × nm per wave.
10. The Polarization output, plugged into a second Polarizer's Sample with the same settings,
    gives the same picture.
11. Coverage 0 on the Sample: the polarizers alone (Malus) there.
12. Retardance changing faster than a pixel fades to the mean instead of aliasing.
13. A picture on Light is multiplied by the transmittance, not tinted by the Light's white.
14. Out-of-range colours keep hue and luminance.

## Recipes (for the docs)

- **Stress art:** Pattern (Rings or a spiral) into Sample, Reading Stress, White light: a
  stressed-plastic look that moves when the pattern does.
- **Camera through polarizers:** a camera into Light and a Pattern into Sample, or the camera
  into Sample (Thickness) for liquid-light colour from its luminance.
- **Analyser sweep:** Spin, or an LFO on Analyser, swaps the colours with their complements.

## Next

- Build it in steps: (1) the Light table GLSL shared with Interference; (2) Polarizer with
  Thickness and the unplugged plate and wedge; (3) Stress reading; (4) the Polarization output.
- Dispersion of birefringence and stacked retarders (Jones) stay on the map.
