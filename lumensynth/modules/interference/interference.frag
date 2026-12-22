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
//   Reflected (0.3.0, #763) puts half a wave between the beams at every wavelength, as a thin
//   film's front surface does to the light it reflects: the fringe term changes sign, so where
//   delta is 0 two equal beams cancel (the black of a film thinned to nothing), and reflected and
//   transmitted light add up to twice the mean. A path offset can only do that at one wavelength.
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
//   phase       R (and G, with pairs) = delta in carrier fringes (R half a fringe more when
//               Reflected, so its fringes stay those of the picture); B = fringe visibility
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

uniform float coherence;
uniform float balance;
uniform float path_offset;
uniform float drift;            // accumulated, nm
uniform float tilt_angle;
uniform float fringe_spacing;
uniform float nm_per_cycle;
uniform float path_scale;
uniform float exposure;
uniform int reflected;

layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_phase;

const vec3 LUMA = LUMEN_LUMA;

struct Beam { vec3 intensity; vec2 phase; float cover; bool pair; };

Beam readBeam(sampler2D tex, int plugged, int kind, int pair)
{
    if (plugged == 0) return Beam(vec3(1.0), vec2(0.0), 1.0, false);
    vec4 v = texelFetch(tex, ivec2(gl_FragCoord.xy), 0);
    if (kind == KIND_PHASE) return Beam(vec3(v.b * v.b), v.rg, v.a, pair == 1);
    if (kind == KIND_PICTURE) return Beam(v.a > 0.0 ? max(v.rgb / v.a, 0.0) : vec3(0.0), vec2(0.0), v.a, false);
    return Beam(vec3(1.0), vec2(v.r, 0.0), v.a, false);
}

// The Light table, lumen_fade and lumen_in_range: shaders/LumenLight.glsl (shared with Polarizer).
// Trig by Taylor series (lumen_cos_cycles), not the driver's sin/cos: some drivers' (Apple's
// software renderer) are only good to ~1e-3, which tilts fringes off their spacing.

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
    LumenFringe fx = lumen_light_at(deltaNm.x);
    float fades = clamp(drive_coherence(coherence), 0.0, 1.0) * lumen_fade(length(vec2(gx.x, gy.x)) / light_lambda);
    float gamma = fx.gamma;
    vec3 fringe = fx.colour.rgb;
    if (pair) {
        LumenFringe fy = lumen_light_at(deltaNm.y);
        fades *= lumen_fade(length(vec2(gx.y, gy.y)) / light_lambda);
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
    float turn_over = reflected == 1 ? -1.0 : 1.0;     // half a wave at every wavelength
    vec3 rgb = (light_color * (i1 + i2) + turn_over * cross * fades * fringe)
             * (covers > 0.0 ? alpha / covers : 0.0) * exp2(exposure);

    rgb = lumen_in_range(rgb);                      // outside the display: towards white, same luminance

    float mean = dot(i1 + i2, LUMA);
    o_picture = vec4(rgb, alpha);
    o_phase = vec4(deltaNm / light_lambda * vec2(1.0, pair ? 1.0 : 0.0) + vec2(reflected == 1 ? 0.5 : 0.0, 0.0),
                   mean > 0.0 ? dot(cross, LUMA) / mean * fades * gamma : 0.0, alpha);
}
