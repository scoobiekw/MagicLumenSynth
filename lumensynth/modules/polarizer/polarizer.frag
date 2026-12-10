// Polarizer (docs/polarizer.md, #20): a Light through a polarizer, a birefringent sample and an
// analyser. For a sample of retardance G nm, fast axis th, polarizer P and analyser A, the
// fraction passed at wavenumber s = 1/lambda is (Sorensen 2013)
//
//   L = cos^2 phi - sin 2t sin 2(t - phi) sin^2(pi G s),    t = th - P, phi = A - P
//
// Summed over the Light's spectrum, sin^2(pi G s) = (1 - cos 2 pi G s) / 2 gives the colour
// S(G) = (W - T(G)) / 2: W the Light's white, T its interference colour from the Light table
// (shaders/LumenLight.glsl, as Interference reads it with path difference G). The transmittance
// per channel is tau = S / W, so a picture shining through takes the sample's colours without
// the Light's white tinting it (a channel where W is near zero or negative, as a laser's
// out-of-gamut colour has, takes the luminance's ratio); unplugged, the Light itself shines
// through and the picture is W L, computed from S directly.
// Retardance changing faster than about one order a pixel fades the cos term by sinc, to the
// mean. Extinction e: crossed polarizers pass e, so L becomes e + (1 - 2e) L.
//
// Inputs, read by kind:
//   Light (illumination)   Picture: I0 per channel (straight), coverage = alpha. Other kinds:
//                          their standard picture reading. Unplugged: the Light's white W.
//   Sample                 Polarization: R x nm_per_wave = retardance, G = fast axis (turns).
//                          Other kinds by Reading:
//                            thickness  Picture: luminance x retardance_scale; Phase: R (cycles)
//                                       x nm_per_wave; Coordinates: distance from the centre x
//                                       retardance_scale. Fast axis: the fast_axis parameter.
//                            stress     the field's scalar reading is an Airy stress function
//                                       phi (canvas long side = 1): sxx = phi_yy, syy = phi_xx,
//                                       txy = -phi_xy (3 x 3 taps); retardance = stress_scale x
//                                       sqrt((sxx - syy)^2 + 4 txy^2), fast axis = the principal
//                                       direction, atan2(2 txy, sxx - syy) / 2.
//                          Where Sample's coverage is under 1 the plate the parameters make fills
//                          in (the transmissions mix by coverage). Unplugged: the plate alone.
//   The plate: retardance (field-driven) + a wedge (wedge nm across the canvas's long side, at
//   wedge_angle), fast axis fast_axis (field-driven). Retardance adds to the sample's too.
//   Polarizer and Analyser are field-driven; Spin (rate) turns both, accumulated in degrees.
//
// Outputs:
//   picture        linear, premultiplied: I0 x transmission x 2^Exposure, alpha = Light's
//                  coverage. Colours outside the display range desaturate (lumen_in_range).
//   polarization   the sample as used: R = retardance / nm_per_wave (waves), G = fast axis
//                  (turns, 0..0.5: an axis repeats every half turn), B = 0, A = the Sample's
//                  coverage (1 unplugged). Another Polarizer reads it as its sample.

uniform sampler2D in_illumination;
uniform sampler2D in_sample;
uniform int plug_illumination, plug_sample;
uniform int kind_illumination, kind_sample;

uniform float polarizer_angle;
uniform float analyser_angle;
uniform float spin;             // accumulated, degrees
uniform float extinction;
uniform int reading;            // 0 thickness, 1 stress
uniform float retardance;
uniform float fast_axis;
uniform float wedge;
uniform float wedge_angle;
uniform float retardance_scale;
uniform float stress_scale;
uniform float nm_per_wave;
uniform float exposure;

layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_polarization;

// sin(2 pi t), t in turns
float sin_turns(float t) { return lumen_cos_cycles(t - 0.25); }

// A wire's value as one straight number (coverage not weighed in): what Thickness and Stress read.
float straight_scalar(vec4 v, int kind)
{
    if (kind == KIND_PICTURE) return v.a > 0.0 ? dot(v.rgb / v.a, LUMEN_LUMA) : 0.0;
    if (kind == KIND_COORDINATES) return length(v.rg);
    return v.r;                                     // Phase: cycles; Polarization: waves
}

float phi_at(ivec2 p)
{
    ivec2 last = ivec2(resolution) - 1;
    return straight_scalar(texelFetch(in_sample, clamp(p, ivec2(0), last), 0), kind_sample);
}

// The Light S(G) passes between crossed polarizers at 45 degrees: (W - T(G)) / 2, its fringe
// term faded by f to the mean.
vec3 crossed_colour(float g, float f) { return 0.5 * (light_color - f * lumen_light_at(g).colour.rgb); }

// The transmittance S / W per channel, clamped 0..1, for a picture shining through. A channel where the
// Light's white is near zero or negative (a laser's out-of-gamut colour) takes the luminance's.
vec3 transmittance(vec3 s)
{
    vec3 w = light_color;
    float y = dot(s, LUMEN_LUMA) / max(dot(w, LUMEN_LUMA), 1e-6);
    vec3 big = step(vec3(0.05), w);
    return clamp(mix(vec3(y), s / max(w, vec3(0.05)), big), 0.0, 1.0);
}

// What passes, for incident light `base` (the Light's white unplugged, a picture plugged) and
// its crossed-at-45 part `s`, with the sample's fast axis th, polarizer p and analyser offset
// phi (turns), with extinction:  e base + (1 - 2e) (cos^2 phi base - sin 2t sin 2(t - phi) s).
vec3 passed(vec3 base, vec3 s, float th, float p, float phi)
{
    float t = th - p;
    float cos2phi = 0.5 + 0.5 * lumen_cos_cycles(2.0 * phi);
    vec3 l = cos2phi * base - sin_turns(2.0 * t) * sin_turns(2.0 * (t - phi)) * s;
    return extinction * base + (1.0 - 2.0 * extinction) * l;
}

// The Light through retardance g nm at fast axis th, for incident i0 (or the Light's white).
vec3 through(vec3 i0, bool lit, float g, float th, float p, float phi, float f)
{
    vec3 s = crossed_colour(g, f);
    return lit ? passed(i0, i0 * transmittance(s), th, p, phi) : passed(light_color, s, th, p, phi);
}

void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    ivec2 px = ivec2(gl_FragCoord.xy);

    // The Light
    vec3 i0 = light_color;
    float cover = 1.0;
    bool lit = plug_illumination == 1;
    if (lit) {
        vec4 v = lumen_picture(texelFetch(in_illumination, px, 0), kind_illumination);
        cover = clamp(v.a, 0.0, 1.0);
        i0 = v.a > 0.0 ? max(v.rgb / v.a, 0.0) : vec3(0.0);
    }

    // The polarizers, in turns
    float p = (drive_polarizer_angle(polarizer_angle) + spin) / 360.0;
    float phi = drive_analyser_angle(analyser_angle) / 360.0;

    // The plate the parameters make: retardance + wedge, at fast_axis
    float turn = wedge_angle / 360.0;
    float plate = drive_retardance(retardance)
                + dot(cn, vec2(lumen_cos_cycles(turn), sin_turns(turn))) * wedge;
    float plateAxis = drive_fast_axis(fast_axis) / 360.0;
    vec2 plateGrad = vec2(dFdx(plate), dFdy(plate));

    // The sample: its retardance (nm, added to the plate's), fast axis (turns), coverage and
    // the retardance's gradient (nm a pixel), for the fade
    float g = 0.0, axis = plateAxis, scover = 0.0;
    vec2 grad = vec2(0.0);
    if (plug_sample == 1) {
        vec4 v = texelFetch(in_sample, px, 0);
        scover = clamp(v.a, 0.0, 1.0);
        if (kind_sample == KIND_POLARIZATION) {
            g = v.r * nm_per_wave;
            axis = v.g;
            grad = vec2(dFdx(g), dFdy(g));
        } else if (reading == 1) {                  // stress: phi's second derivatives
            float h = 1.0 / ref;                    // a pixel, in canvas long sides
            float c = phi_at(px);
            float xx = (phi_at(px + ivec2(1, 0)) - 2.0 * c + phi_at(px - ivec2(1, 0))) / (h * h);
            float yy = (phi_at(px + ivec2(0, 1)) - 2.0 * c + phi_at(px - ivec2(0, 1))) / (h * h);
            // canvas y is down, texel rows go up: d/dy_canvas = -d/drow
            float xy = -(phi_at(px + ivec2(1, 1)) - phi_at(px + ivec2(1, -1))
                       - phi_at(px + ivec2(-1, 1)) + phi_at(px + ivec2(-1, -1))) / (4.0 * h * h);
            float sxx = yy, syy = xx, txy = -xy;
            g = stress_scale * length(vec2(sxx - syy, 2.0 * txy));
            axis = (sxx == syy && txy == 0.0) ? plateAxis : atan(2.0 * txy, sxx - syy) / (4.0 * LUMEN_PI);
            grad = vec2(dFdx(g), dFdy(g));
        } else if (kind_sample == KIND_PHASE) {     // thickness from cycles: a seam's whole cycles don't fade
            g = v.r * nm_per_wave;
            vec2 d = vec2(dFdx(v.r), dFdy(v.r));
            grad = (d - floor(d + 0.5)) * nm_per_wave;
        } else {                                    // thickness
            g = straight_scalar(v, kind_sample) * retardance_scale;
            grad = vec2(dFdx(g), dFdy(g));
        }
    }

    // Orders a pixel, at the Light's carrier wavelength; the fades of the plate and the sample
    float fPlate = lumen_fade(length(plateGrad) / light_lambda);
    float fSample = lumen_fade(length(plateGrad + grad) / light_lambda);
    vec3 alone = through(i0, lit, plate, plateAxis, p, phi, fPlate);
    vec3 both = scover > 0.0 ? through(i0, lit, plate + g, axis, p, phi, fSample) : alone;

    vec3 rgb = lumen_in_range(mix(alone, both, scover) * exp2(exposure)) * cover;
    o_picture = vec4(rgb, cover);
    float usedG = plate + scover * g;
    float usedAxis = scover > 0.0 ? axis : plateAxis;
    o_polarization = vec4(usedG / nm_per_wave, mod(usedAxis, 0.5), 0.0, plug_sample == 1 ? scover : 1.0);
}
