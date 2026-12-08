// Interference (#28 as amended): two beams of a Light, partially coherent.
//
//   I = I1 + I2 + 2 sqrt(I1 I2) * Coherence * sinc(pi f) * cos 2 pi delta
//
// delta = phase A - phase B + Path, in fringes (path difference over the Light's wavelength);
// f = fringes per pixel, from delta's derivative. With phase pairs on both beams, delta is per
// component, Path adds to both, and the two fringe terms (and fades) multiply.
//
// Inputs, read by kind:
//   Beam A, B   Picture: intensity per channel (amplitude = sqrt), phase 0, coverage = alpha.
//               Phase: its phase (cycles), amplitude from its B channel, coverage = alpha.
//               Coordinates, Polarization: the standard scalar reading (R) as phase.
//               Unplugged: amplitude 1, phase 0, full coverage.
//   Path        Picture: luminance x path_scale nm. Phase: R x nm_per_cycle nm. Other kinds:
//               R x path_scale nm. Unplugged: tilt fringes, fringe_spacing of them across the
//               canvas's long side at tilt_angle (0 = fringes vary along +x; +y is down, so a
//               positive angle turns clockwise). Where Path's coverage is under 1, the tilt
//               fills in (a field's missing coverage falls back to the module's parameters).
//   path_offset + drift (drift is the host-accumulated position, nm) add everywhere.
//
// Outputs:
//   picture     linear, premultiplied; alpha = max of the beams' coverages (unplugged = full).
//               Fringes form only where both beams are present, so where one beam has no
//               coverage the other shows through without fringes. Exposure 0: two equal unit
//               beams average 1.0. Colours outside the display range desaturate towards white
//               at the same luminance.
//   phase       R (and G, with pairs) = delta in fringes; B = fringe visibility; A = alpha.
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

uniform int light;              // 0 = Laser
uniform vec3 light_color;       // host service "light": the Light's white, luminance 1
uniform float light_lambda;     // nm in one fringe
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

vec2 wrapped(vec2 d) { return d - floor(d + 0.5); }

// Trig by Taylor series, not the driver's sin/cos: some drivers' (Apple's software renderer) are
// only good to ~1e-3, which tilts fringes off their spacing and, in sin(x)/x near x = 0, loses
// a percent of fringe visibility.

// cos(2 pi t), t in cycles: reduced to [-pi, pi], series to x^20 (under 1e-8)
float cosCycles(float t)
{
    float x = 2.0 * PI * (t - floor(t + 0.5));
    float x2 = x * x;
    float c = 1.0;
    for (int k = 10; k >= 1; k--) c = 1.0 - c * x2 / float((2 * k - 1) * (2 * k));
    return c;
}

// sin(pi f) / (pi f), series to x^18 (under 1e-8 at f = 1); 0 past f = 1
float fade(float f)
{
    if (f >= 1.0) return 0.0;
    float x2 = PI * PI * f * f;
    float s = 1.0;
    for (int k = 9; k >= 1; k--) s = 1.0 - s * x2 / float((2 * k) * (2 * k + 1));
    return s;
}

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
    float tilt = dot(cn, vec2(cosCycles(turn), cosCycles(turn - 0.25))) * fringe_spacing * light_lambda;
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
    vec2 deltaNm = cycles * nm_per_cycle + vec2(nm + path_offset + drift);
    vec2 delta = deltaNm / light_lambda;

    vec2 gx = wrapped(dFdx(cycles)) * nm_per_cycle + vec2(dFdx(nm));
    vec2 gy = wrapped(dFdy(cycles)) * nm_per_cycle + vec2(dFdy(nm));
    float vis = coherence * fade(length(vec2(gx.x, gy.x)) / light_lambda);
    float fringe = cosCycles(delta.x);
    if (pair) {
        vis *= fade(length(vec2(gx.y, gy.y)) / light_lambda);
        fringe *= cosCycles(delta.y);
    }

    vec3 i1 = a.intensity * a.cover * clamp(1.0 - balance, 0.0, 1.0);
    vec3 i2 = b.intensity * b.cover * clamp(1.0 + balance, 0.0, 1.0);
    vec3 cross = 2.0 * sqrt(a.intensity * b.intensity * clamp(1.0 - balance, 0.0, 1.0)
                            * clamp(1.0 + balance, 0.0, 1.0)) * min(a.cover, b.cover) * vis;
    vec3 rgb = light_color * (i1 + i2 + cross * fringe) * (0.5 * exp2(exposure));

    float y = max(dot(rgb, LUMA), 0.0);             // outside the display: towards white, same luminance
    float m = min(rgb.r, min(rgb.g, rgb.b));
    if (m < 0.0) rgb = y > 0.0 ? mix(vec3(y), rgb, y / (y - m)) : vec3(0.0);

    float alpha = max(a.cover, b.cover);
    float mean = dot(i1 + i2, LUMA);
    o_picture = vec4(rgb, alpha);
    o_phase = vec4(delta.x, pair ? delta.y : 0.0, mean > 0.0 ? dot(cross, LUMA) / mean : 0.0, alpha);
}
