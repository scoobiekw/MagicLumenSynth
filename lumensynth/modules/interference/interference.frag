// Interference (#28 as amended): two beams of a Light, partially coherent.
//
//   I = I1 + I2 + 2 sqrt(I1 I2) * Coherence * sinc(pi f) * T(delta)
//
// delta = phase A - phase B + Path, the path difference in nm; T(delta) is the Light's
// interference colour there, from its spectral table (host service "light", spectral.py):
// a Laser's colour x cos(2 pi delta / lambda), a band's or a white's fringes fading with
// |gamma(delta)|, two lines' beating. f = fringes per pixel, from delta's derivative over the
// Light's carrier wavelength. With phase pairs on both beams, delta is per component, Path adds
// to both, and the two fringe terms (and fades) multiply: the colour of the first set times the
// luminance fringe of the second.
//
// Inputs, read by kind:
//   Beam A, B   Picture: intensity per channel (amplitude = sqrt), phase 0, coverage = alpha.
//               Phase: its phase (cycles), amplitude from its B channel, coverage = alpha.
//               Coordinates, Polarization: the standard scalar reading (R) as phase.
//               Unplugged: amplitude 1, phase 0, full coverage.
//   Path        Picture: luminance x path_scale nm. Phase: R x nm_per_cycle nm. Other kinds:
//               R x path_scale nm. Unplugged: tilt fringes, fringe_spacing of them (at the
//               carrier wavelength) across the canvas's long side at tilt_angle (0 = fringes
//               vary along +x; +y is down, so a positive angle turns clockwise). Where Path's
//               coverage is under 1, the tilt fills in (a field's missing coverage falls back
//               to the module's parameters).
//   path_offset + drift (drift is the host-accumulated position, nm) add everywhere.
//   Coherence, Balance and Path offset are field-driven (#28): a wire into one varies it per
//   pixel (drive_<id>, graph.py), Coherence and Balance clamped to their ranges, and a Path
//   offset that varies across the canvas counts in the fringe frequency as Path does.
//
// Outputs:
//   picture     linear, premultiplied; alpha = max of the beams' coverages (unplugged = full).
//               Fringes form only where both beams are present, so where one beam has no
//               coverage the other shows through without fringes, at its own intensity. The
//               straight colour is the coverage-weighted mean of the beams, x 2^Exposure: at
//               Exposure 0 two equal unit beams average 1.0, and so does one alone. Colours
//               outside the display range (negative components) desaturate towards white at
//               the same luminance and hue.
//   phase       R (and G, with pairs) = delta in carrier fringes; B = fringe visibility
//               (|gamma|, Coherence and the pixel fade included); A = alpha.
//
// Fringe frequency: the derivative of each phase input is wrapped to [-0.5, 0.5) cycles per
// pixel before it counts, so an unwrapped phase's seam (a jump of whole cycles, as atan-based
// patterns have) doesn't read as fine fringes and fade a line into the picture. Fringes past
// one per pixel (sinc's first zero) fade to the mean: sinc's negative lobes would be aliases.

uniform sampler2D in_beam_a;
uniform sampler2D in_beam_b;
uniform sampler2D in_path;
uniform int plug_beam_a, plug_beam_b, plug_path;
uniform int kind_beam_a, kind_beam_b, kind_path;
uniform int pair_beam_a, pair_beam_b;

uniform sampler2D light_table;  // host service "light" (services.py)
uniform vec3 light_color;       // the Light's white, luminance 1
uniform float light_lambda;     // carrier: nm in one fringe
uniform float light_extent;     // nm the table spans
uniform int light_repeats;      // 1: the table repeats every light_extent; 0: no fringes past it
uniform float coherence;
uniform float balance;
uniform float path_offset;
uniform float drift;            // accumulated, nm
uniform float tilt_angle;
uniform float fringe_spacing;
uniform float nm_per_cycle;
uniform float path_scale;
uniform float exposure;

layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_phase;

const float PI = 3.14159265358979;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);     // Rec.709

struct Beam { vec3 intensity; vec2 phase; float cover; bool pair; };

Beam readBeam(sampler2D tex, int plugged, int kind, int pair)
{
    if (plugged == 0) return Beam(vec3(1.0), vec2(0.0), 1.0, false);
    vec4 v = texelFetch(tex, ivec2(gl_FragCoord.xy), 0);
    if (kind == KIND_PHASE) return Beam(vec3(v.b * v.b), v.rg, v.a, pair == 1);
    if (kind == KIND_PICTURE) return Beam(v.a > 0.0 ? max(v.rgb / v.a, 0.0) : vec3(0.0), vec2(0.0), v.a, false);
    return Beam(vec3(1.0), vec2(v.r, 0.0), v.a, false);
}

// Trig by Taylor series (lumen_cos_cycles, and the series below), not the driver's sin/cos: some
// drivers' (Apple's software renderer) are only good to ~1e-3, which tilts fringes off their
// spacing and, in sin(x)/x near x = 0, loses a percent of fringe visibility.

// sin(pi f) / (pi f), series to x^18 (under 1e-8 at f = 1); 0 past f = 1
float fade(float f)
{
    if (f >= 1.0) return 0.0;
    float x2 = PI * PI * f * f;
    float s = 1.0;
    for (int k = 9; k >= 1; k--) s = 1.0 - s * x2 / float((2 * k) * (2 * k + 1));
    return s;
}

// The Light at path difference d nm: its interference colour T(d) (rgb) and luminance (a), and
// |gamma(d)|. T is even in d. Texel centres, clamp to edge: no blend with the far end at d = 0.
struct Fringe { vec4 colour; float gamma; };

Fringe lightAt(float d)
{
    d = abs(d);
    float u = light_repeats == 1 ? fract(d / light_extent) : d / light_extent;
    if (u > 1.0) return Fringe(vec4(0.0), 0.0);
    float n = float(textureSize(light_table, 0).x);
    float x = (u * (n - 1.0) + 0.5) / n;
    vec4 re = texture(light_table, vec2(x, 0.25));
    vec4 im = texture(light_table, vec2(x, 0.75));
    float carrier = fract(d / light_lambda);         // cycles
    return Fringe(re * lumen_cos_cycles(carrier) - im * lumen_cos_cycles(carrier - 0.25), length(vec2(re.a, im.a)));
}

vec2 wrapped(vec2 d) { return d - floor(d + 0.5); }

void main()
{
    Beam a = readBeam(in_beam_a, plug_beam_a, kind_beam_a, pair_beam_a);
    Beam b = readBeam(in_beam_b, plug_beam_b, kind_beam_b, pair_beam_b);
    bool pair = a.pair && b.pair;
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;

    // delta in nm = cycles * nm_per_cycle (phases: may have seams) + nm (smooth)
    vec2 cycles = a.phase - b.phase;
    float turn = tilt_angle / 360.0;
    float tilt = dot(cn, vec2(lumen_cos_cycles(turn), lumen_cos_cycles(turn - 0.25))) * fringe_spacing * light_lambda;
    float nm = tilt;
    if (plug_path == 1) {
        vec4 v = texelFetch(in_path, ivec2(gl_FragCoord.xy), 0);
        float cover = clamp(v.a, 0.0, 1.0);
        if (kind_path == KIND_PHASE) {
            cycles += vec2(v.r * cover);
            nm = tilt * (1.0 - cover);
        } else {
            float reading = kind_path == KIND_PICTURE ? (v.a > 0.0 ? dot(v.rgb / v.a, LUMA) : 0.0) : v.r;
            nm = mix(tilt, reading * path_scale, cover);
        }
    }
    nm += drive_path_offset(path_offset);
    vec2 deltaNm = cycles * nm_per_cycle + vec2(nm + drift);

    vec2 gx = wrapped(dFdx(cycles)) * nm_per_cycle + vec2(dFdx(nm));
    vec2 gy = wrapped(dFdy(cycles)) * nm_per_cycle + vec2(dFdy(nm));
    Fringe fx = lightAt(deltaNm.x);
    float fades = clamp(drive_coherence(coherence), 0.0, 1.0) * fade(length(vec2(gx.x, gy.x)) / light_lambda);
    float gamma = fx.gamma;
    vec3 fringe = fx.colour.rgb;
    if (pair) {
        Fringe fy = lightAt(deltaNm.y);
        fades *= fade(length(vec2(gx.y, gy.y)) / light_lambda);
        gamma *= fy.gamma;
        fringe *= fy.colour.a;
    }

    // Balance weighs the beams (A only at -1, B only at +1) as it does their coverage in the
    // mean, so a beam turned all the way down counts as absent: "A only" is beam A alone.
    float bal = clamp(drive_balance(balance), -1.0, 1.0);
    float wa = clamp(1.0 - bal, 0.0, 1.0), wb = clamp(1.0 + bal, 0.0, 1.0);
    vec3 i1 = a.intensity * a.cover * wa;
    vec3 i2 = b.intensity * b.cover * wb;
    vec3 cross = 2.0 * sqrt(a.intensity * b.intensity * wa * wb) * min(a.cover, b.cover);
    float alpha = max(a.cover, b.cover);
    float covers = a.cover * wa + b.cover * wb;     // the coverage-weighted mean of the beams
    vec3 rgb = (light_color * (i1 + i2) + cross * fades * fringe)
             * (covers > 0.0 ? alpha / covers : 0.0) * exp2(exposure);

    float y = max(dot(rgb, LUMA), 0.0);             // outside the display: towards white, same luminance
    float m = min(rgb.r, min(rgb.g, rgb.b));
    if (m < 0.0) rgb = y > 0.0 ? mix(vec3(y), rgb, y / (y - m)) : vec3(0.0);

    float mean = dot(i1 + i2, LUMA);
    o_picture = vec4(rgb, alpha);
    o_phase = vec4(deltaNm / light_lambda * vec2(1.0, pair ? 1.0 : 0.0),
                   mean > 0.0 ? dot(cross, LUMA) / mean * fades * gamma : 0.0, alpha);
}
