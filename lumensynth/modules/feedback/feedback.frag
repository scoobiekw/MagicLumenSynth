// Feedback (scoobiekw/MagicLumenSynth#258): draws the picture back under itself, moved, faded,
// keyed and walked round the hue circle, so it repeats and trails. It keeps its own loop: the
// `loop` output, whose last frame it reads as history_loop (manifest "history"), apart from the
// `picture` it shows, so the two keys can differ:
//   entry key   which parts of the picture go into the loop
//   reveal key  where the repeats show through the picture
// Its service (services.py, "feedback") says what a shader can't remember: the seconds since the
// last frame, and whether Reset fired, Freeze holds, the picture enters this frame (On the beat)
// or the frame takes the master clock into another beat, and by how much of one (Invert, below);
// and, with Auto gain (Trails), the gain per second it steers the loop by from its mean brightness
// (feedback_gain: 1 with it off).
//
//   Trails   loop    = combine(entry, trail), trail = the loop as last drawn, transformed,
//                      blurred, walked and faded by `steps` = the frame's seconds, so trails
//                      look the same at any frame rate, and times feedback_gain ^ steps
//            picture = combine(input, trail x reveal)
//   Copies   loop    = the picture as last let in (every frame, or on the beat)
//            picture = combine(input, copies 1 .. N of the loop x reveal), copy k transformed k
//                      times, blurred, walked and faded by `steps` = k
// A repeat's transform grows it by zoom and turns it by rotate about the pivot, then moves it by
// the offset (each read per pixel, as field-driven parameters), all to the power of steps.
// In Log-polar (#295) there is no offset, and where it reads is folded (ring()): in log-polar
// coordinates about the pivot (ln radius, angle), zoom and rotate are slides, and the fold repeats
// the ring from R = half the canvas's short side in to R / scale every ln(scale) of ln radius, so
// the picture repeats once a ring, endlessly in and out, and nothing comes in from the edges. The
// loop, and Copies' copy after copy, are worked out in these nested rings; with spiral k != 0 the
// repeats are then shown through Escher's map (spiralled()): w = ln(radius / R) + i angle times
// 1 + i k ln(scale) / 2 pi, folded into the ring, so going once round steps k rings. That map
// keeps shapes (conformal) and has no seam where the angle wraps, but it isn't the identity in
// the ring, so it is applied once, to what is shown: in the loop it would compound every frame.
//
// Colour is linear and premultiplied, as wires carry it. The hue walk is in OKLCH; the loop keeps
// colours outside sRGB's gamut as they are (negative channels), so walking doesn't wear chroma
// away, and what is shown is brought back into it by lowering chroma at the same hue and
// lightness (values over 1 are kept: they aren't out of gamut). NaN and Inf read as transparent
// black and values are clamped to +-LIMIT, so a bad frame can't stick in the loop.
//
// Invert and Contrast (scoobiekw/MagicLumenSynth#873) are the two controls of a real video
// feedback loop it lacked: the camera's luminance inversion and the monitor's contrast (J. P.
// Crutchfield, "Space-time dynamics in video feedback", Physica D 10 (1984) 229-245, Table I; he
// models the loop as a reaction-diffusion equation, blur the diffusion and the contrast curve the
// reaction, which is why a loop with them grows rings and fronts where a fading trail doesn't).
// Both are taken with the walks, on OKLCH lightness about mid-grey (L = 0.5: 12.5% linear
// luminance), hue and chroma kept as the lightness walk keeps them, so a negative is the
// same colour, as light as it was dark (video's luminance inversion, not RGB's complement), and a
// second one gives the colour back; alpha is kept, so what is transparent stays so. Out-of-range
// colours they leave (a dark one with chroma) are the loop's to keep and in_gamut()'s to show.
// Neither cuts the loop off at white: a hair off its default, each leaves a lightness over 1
// (Add's, Auto gain's) all but where it was, so a fader leaving the default changes nothing at once.
//   invert    a repeat's distance from mid-grey times 1 - 2 invert: its negative mixed in by
//             invert. Its repeat is a copy in Copies and, in Trails, a beat of the master clock
//             (not a second, as the walks': the loop turns in time with the music, and stands
//             while the clock does). `turns` repeats on that is |1 - 2 invert| ^ turns, with the
//             sign turned on each whole repeat when invert is past 0.5: on every odd copy, and
//             in Trails, where a frame is a fraction of a beat (feedback_beats), on the frames
//             feedback_beat marks. A negative has no half-way that composes (no real t has
//             t * t = -1), so the loop turns over all at once, on the beat, at any frame rate.
//             It turns before the picture enters: with On the beat, what a beat lets in goes in
//             as it is, over echoes that have just turned, so they alternate by their age.
//   contrast  the slope at mid-grey, contrast ^ steps. Over 1 it is lightness's odds,
//             l / (1 - l), to that power: an S-curve through 0, mid-grey and 1 that can't leave
//             0 .. 1, and what is over 1 comes toward 1, its distance divided by the slope, as
//             a monitor saturates. Under 1 it is the distance from mid-grey times it, as Color's
//             contrast: the odds' curve is endlessly steep at black and white there, and would
//             lift a camera's noise off a black that stayed put. Either way one of contrast a
//             then one of b is one of a b, so a second of frames is the same curve at any frame
//             rate.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int repeat;                 // 0 trails, 1 copies
uniform float decay;
uniform float copies;
uniform float zoom, rotate, offset_x, offset_y, pivot_x, pivot_y;
uniform int edge;                   // 0 clamp, 1 wrap, 2 mirror
uniform int space;                  // 0 plane, 1 log-polar
uniform float scale, spiral;
uniform float blur;
uniform int combine;                // 0 over, 1 add, 2 screen, 3 max
uniform float hue_walk, chroma_walk, lightness_walk;
uniform float invert, contrast;
uniform float entry_threshold, entry_softness;
uniform int entry_invert;
uniform float reveal_threshold, reveal_softness;
uniform int reveal_invert;
uniform float feedback_dt;
uniform float feedback_gain;        // Auto gain's, per second (1: off)
uniform int feedback_reset, feedback_frozen, feedback_capture;
uniform float feedback_beats;       // beats of the master clock since the last frame
uniform int feedback_beat;          // 1 on a frame that takes the master clock into another beat

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 loop;

const float LIMIT = 1024.0;         // the most a channel holds in the loop
const int MOST_COPIES = 32;         // the manifest's copies range
const float MOST_CHROMA = 0.5;      // chroma_walk grows chroma no further (sRGB's most is ~0.32)
const float LEAST_TURN = 0.001;     // the least of a repeat's distance from mid-grey Invert leaves (at 0.5)

vec4 safe(vec4 v)
{
    if (any(isnan(v)) || any(isinf(v)) || any(notEqual(v, v))) return vec4(0.0);     // v != v: NaN where isnan is folded away
    return vec4(clamp(v.rgb, -LIMIT, LIMIT), clamp(v.a, 0.0, 1.0));
}

// -- reading: the input and the loop at a point (px, as gl_FragCoord), the edge mode applied --

int edging()                        // the edge mode: Log-polar hides it, and clamps (its fold mostly keeps reads in)
{
    return space == 1 ? 0 : edge;
}

vec2 edged(vec2 q)
{
    int edge = edging();
    if (edge == 1) return mod(q, resolution);
    if (edge == 2) {
        vec2 m = mod(q, 2.0 * resolution);
        return mix(m, 2.0 * resolution - m, step(resolution, m));
    }
    return q;                       // clamp: the reads clamp at the edge
}

vec4 input_texel(ivec2 i)            // the edge mode on texels too, so a wrap or mirror has no seam
{
    ivec2 n = ivec2(resolution);
    int edge = edging();
    if (edge == 1) i = (i + n) % n;         // a tap past the seam (GLSL's % isn't defined below 0)
    else if (edge == 2) {
        for (int k = 0; k < 2; k++) {
            if (i[k] >= n[k]) i[k] = 2 * n[k] - 1 - i[k];
            if (i[k] < 0) i[k] = -i[k] - 1;
        }
    }
    i = clamp(i, ivec2(0), n - 1);
    return safe(lumen_picture(texelFetch(in_picture, i, 0), kind_picture));
}

vec4 input_at(vec2 q)               // bilinear (wires are read texel by texel)
{
    if (plug_picture == 0) return vec4(0.0);
    vec2 t = edged(q) - 0.5, f = fract(t);
    ivec2 i = ivec2(floor(t));
    return mix(mix(input_texel(i), input_texel(i + ivec2(1, 0)), f.x),
               mix(input_texel(i + ivec2(0, 1)), input_texel(i + ivec2(1, 1)), f.x), f.y);
}

float key(vec4 v, float threshold, float softness, int invert)
{
    float level = lumen_key_luminance(lumen_encode_srgb(v.rgb));       // the picture over black
    float m = softness > 0.0 ? clamp((level - threshold) / softness + 0.5, 0.0, 1.0) : step(threshold, level);
    return invert == 1 ? 1.0 - m : m;
}

vec4 entry_at(vec2 q)
{
    vec4 v = input_at(q);
    return v * key(v, entry_threshold, entry_softness, entry_invert);
}

vec4 loop_at(vec2 q)                // the loop as last drawn
{
    return feedback_reset == 1 ? vec4(0.0) : safe(history_loop(1.0, edged(q)));
}

// The loop at q by Catmull-Rom (9 bilinear reads), held within the 4 texels round it: Trails read
// it every frame, and bilinear's blur would build up faster the more frames a second there are.
vec4 loop_sharp(vec2 q)
{
    if (feedback_reset == 1) return vec4(0.0);
    vec2 texel = resolution / vec2(textureSize(lumen_history_loop, 0).xy);     // canvas px a texel
    vec2 t = edged(q) / texel, t1 = floor(t - 0.5) + 0.5, f = t - t1;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f)), w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f)), w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2, t12 = t1 + w2 / w12;
    vec2 at[3] = vec2[3]((t1 - 1.0) * texel, t12 * texel, (t1 + 2.0) * texel);
    vec2 w[3] = vec2[3](w0, w12, w3);
    vec4 v = vec4(0.0);
    for (int y = 0; y < 3; y++)
        for (int x = 0; x < 3; x++)
            v += history_loop(1.0, vec2(at[x].x, at[y].y)) * w[x].x * w[y].y;
    vec4 a = history_loop(1.0, t1 * texel), b = history_loop(1.0, (t1 + vec2(1.0, 0.0)) * texel);
    vec4 c = history_loop(1.0, (t1 + vec2(0.0, 1.0)) * texel), d = history_loop(1.0, (t1 + 1.0) * texel);
    return safe(clamp(v, min(min(a, b), min(c, d)), max(max(a, b), max(c, d))));
}

vec4 source_at(vec2 q, bool live)   // what is repeated: the loop, or (Copies, let in now) the entry
{
    return live ? entry_at(q) : loop_at(q);
}

vec4 blurred(vec2 q, float r, bool live, bool sharp)
{
    vec4 v = sharp ? loop_sharp(q) : source_at(q, live);
    if (r < 0.05) return v;
    return 0.5 * v + 0.125 * (source_at(q + vec2(r, r), live) + source_at(q + vec2(-r, r), live)
                              + source_at(q + vec2(r, -r), live) + source_at(q + vec2(-r, -r), live));
}

// -- the transform: where a repeat `steps` on reads from, for the pixel at p --

const float TAU = 6.28318530718;

vec2 folded(vec2 d, float k)        // a point about the pivot, its log-polar w times 1 + i k, folded into the ring
{
    float s = log(clamp(scale, 2.0, 16.0)), outer = log(0.5 * min(resolution.x, resolution.y));
    vec2 w = vec2(log(max(length(d), 1e-4)) - outer, atan(d.y, d.x));     // 0 at the outer ring
    w = vec2(w.x - k * w.y, w.y + k * w.x);        // once round (2 pi i) is then -2 pi k: whole rings
    return exp(outer + mod(w.x, s) - s) * vec2(cos(w.y), sin(w.y));
}

vec2 ring(vec2 d)                   // Log-polar: nested rings (in the ring itself, d as it is)
{
    return folded(d, 0.0);
}

vec2 pivot_at()
{
    return (vec2(0.5) + vec2(drive_pivot_x(pivot_x), drive_pivot_y(pivot_y))) * resolution;
}

vec2 spiralled(vec2 p)              // where the repeats shown at p are worked out (p but in a Log-polar spiral)
{
    if (space != 1 || round(spiral) == 0.0) return p;
    vec2 pivot = pivot_at();
    return pivot + folded(p - pivot, log(clamp(scale, 2.0, 16.0)) * round(spiral) / TAU);
}

vec2 back(vec2 q, float steps)
{
    vec2 pivot = pivot_at();
    vec2 offset = space == 1 ? vec2(0.0) : vec2(drive_offset_x(offset_x), drive_offset_y(offset_y)) * resolution * steps;
    float z = pow(max(drive_zoom(zoom), 0.01), steps);
    float a = -radians(drive_rotate(rotate)) * steps;
    vec2 d = (q - offset - pivot) / z;
    d = vec2(cos(a) * d.x - sin(a) * d.y, sin(a) * d.x + cos(a) * d.y);
    return pivot + (space == 1 ? ring(d) : d);
}

// -- colour: OKLab (Björn Ottosson's) on linear sRGB --

vec3 cbrt3(vec3 x)
{
    return sign(x) * pow(abs(x), vec3(1.0 / 3.0));
}

vec3 oklab(vec3 c)
{
    vec3 lms = cbrt3(mat3(0.4122214708, 0.2119034982, 0.0883024619,
                          0.5363325363, 0.6806995451, 0.2817188376,
                          0.0514459929, 0.1073969566, 0.6299787005) * c);
    return mat3(0.2104542553, 1.9779984951, 0.0259040371,
                0.7936177850, -2.4285922050, 0.7827717662,
                -0.0040720468, 0.4505937099, -0.8086757660) * lms;
}

vec3 linear_srgb(vec3 lab)
{
    vec3 lms = mat3(1.0, 1.0, 1.0,
                    0.3963377774, -0.1055613458, -0.0894841775,
                    0.2158037573, -0.0638541728, -1.2914855480) * lab;
    return mat3(4.0767416621, -1.2684380046, -0.0041960863,
                -3.3077115913, 2.6097574011, -0.7034186147,
                0.2309699292, -0.3413193965, 1.7076147010) * (lms * lms * lms);
}

bool inverts(float turns, bool odd)  // whether Invert changes a repeat `turns` of its own repeats on
{
    return invert != 0.0 && turns > 0.0 && (odd || invert < 1.0);     // at 1 nothing is lost: only the turn
}

// Invert, `turns` of its repeats on, and Contrast, `steps` repeats on, on a lightness.
float toned(float l, float steps, float turns, bool odd)
{
    if (inverts(turns, odd)) {
        // no less than LEAST_TURN is left, so a fader crossing 0.5 greys Trails by what its frames
        // there take, not wholly on the one frame that lands on it
        float turn = 1.0 - 2.0 * invert;
        l = 0.5 + (l - 0.5) * pow(max(abs(turn), LEAST_TURN), turns) * (turn < 0.0 && odd ? -1.0 : 1.0);
        l = max(l, 0.0);            // the negative of a lightness over 1
    }
    float slope = pow(max(contrast, 0.01), steps);
    if (contrast < 1.0) l = 0.5 + (l - 0.5) * slope;
    else if (contrast > 1.0 && l >= 1.0) l = 1.0 + (l - 1.0) / slope;
    else if (contrast > 1.0) {
        // by the lesser odds, which are 0 .. 1 whichever side of mid-grey: no power overflows
        float d = l - 0.5, r = pow((0.5 - abs(d)) / (0.5 + abs(d)), slope);
        l = 0.5 + sign(d) * 0.5 * (1.0 - r) / (1.0 + r);
    }
    return l;
}

// The hue walk, `steps` repeats on, then Invert, `turns` of its repeats on (copies, or in Trails
// beats), and Contrast; `odd`: this is an odd repeat (Copies), or the frame of a beat (Trails).
// What changes nothing is left out, so a loop it doesn't touch isn't worn by a trip through OKLab:
// Trails between beats at Invert 1, or with the clock standing still.
vec4 walk(vec4 v, float steps, float turns, bool odd)
{
    bool tones = inverts(turns, odd) || contrast != 1.0;
    if (v.a <= 1e-6 || steps <= 0.0 || (hue_walk == 0.0 && chroma_walk == 0.0 && lightness_walk == 0.0 && !tones)) return v;
    vec3 lab = oklab(v.rgb / v.a);
    float c = length(lab.yz), h = atan(lab.z, lab.y) + radians(hue_walk) * steps;
    float grown = max(c + chroma_walk * steps, 0.0);
    c = chroma_walk > 0.0 ? min(grown, max(c, MOST_CHROMA)) : grown;
    float l = max(lab.x + lightness_walk * steps, 0.0);
    if (tones) l = toned(l, steps, turns, odd);
    // a grey has no hue (atan(0, 0) is undefined), and a black turned white must stay a grey
    vec2 ab = c > 0.0 ? c * vec2(cos(h), sin(h)) : vec2(0.0);
    return vec4(linear_srgb(vec3(l, ab)) * v.a, v.a);
}

vec4 in_gamut(vec4 v)               // negative channels: less chroma, same hue and lightness
{
    if (v.a <= 1e-6 || min(v.r, min(v.g, v.b)) >= 0.0) return v;
    vec3 lab = oklab(v.rgb / v.a);
    if (lab.x <= 0.0) return vec4(0.0, 0.0, 0.0, v.a);
    float lo = 0.0, hi = 1.0;
    for (int i = 0; i < 16; i++) {
        float t = 0.5 * (lo + hi);
        vec3 c = linear_srgb(vec3(lab.x, lab.yz * t));
        if (min(c.r, min(c.g, c.b)) >= 0.0) lo = t; else hi = t;
    }
    return vec4(max(linear_srgb(vec3(lab.x, lab.yz * lo)), 0.0) * v.a, v.a);
}

vec4 combined(vec4 top, vec4 under)
{
    if (combine == 1) return top + under;
    if (combine == 2) return top + under - min(top, 1.0) * min(under, 1.0);
    if (combine == 3) {             // max: chosen on what under shows, so the loop keeps its own colour
        vec3 over = vec3(greaterThan(top.rgb, in_gamut(under).rgb));
        return vec4(mix(under.rgb, top.rgb, over), max(top.a, under.a));
    }
    return top + under * (1.0 - top.a);
}

float kept(float steps)             // what is left after `steps` repeats of decay
{
    return steps <= 0.0 ? 1.0 : pow(max(1.0 - decay, 0.0), steps);
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec4 here = input_at(p);
    float reveal = key(here, reveal_threshold, reveal_softness, reveal_invert);
    bool frozen = feedback_frozen == 1, live = feedback_capture == 1 && !frozen;
    vec4 repeats = vec4(0.0);
    vec2 shown = spiralled(p);
    if (repeat == 0) {
        vec4 trail;
        if (frozen) {
            trail = loop_at(p);
            loop = trail;
            if (shown != p) trail = loop_at(shown);
        } else {
            float s = feedback_dt;
            float gained = feedback_gain == 1.0 ? 1.0 : pow(feedback_gain, s);
            bool beat = feedback_beat == 1;
            trail = walk(blurred(back(p, s), blur * resolution.y * sqrt(s), false, true), s, feedback_beats, beat) * (kept(s) * gained);
            loop = safe(combined(live ? entry_at(p) : vec4(0.0), trail));
            if (shown != p)
                trail = walk(blurred(back(shown, s), blur * resolution.y * sqrt(s), false, true), s, feedback_beats, beat) * (kept(s) * gained);
        }
        repeats = in_gamut(trail);
    } else {
        loop = live ? entry_at(p) : loop_at(p);
        int n = int(clamp(copies, 1.0, float(MOST_COPIES)));
        vec2 q = shown;
        for (int k = 1; k <= MOST_COPIES; k++) {        // front to back: each copy goes under the last
            if (k > n) break;
            float s = float(k);
            q = back(q, 1.0);
            repeats = combined(repeats, in_gamut(walk(blurred(q, blur * resolution.y * sqrt(s), live, false), s, s, k % 2 == 1) * kept(s)));
        }
    }
    picture = safe(combined(here, repeats * reveal));
}
