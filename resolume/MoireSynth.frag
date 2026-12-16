// Magic Moire Studio "Moire Synth": two patterns (carriers A and B) interfering in one
// Resolume (FFGL) source.
//
// Unlike two Moire Pattern clips blended by Resolume, A and B meet here as phase
// fields (shaders/MoireField.glsl, which CMake puts in front of this file), so the mix can
// do what layer blending can't: draw only the beat between them (Moire), let B shift
// A's lines (Phase shift) or bend A's space (Warp), and colour by the interference.
//
// Every live change is seamless. The plugin (MoireSynth.cpp) doesn't pass the raw
// parameters through; it sends what should be on screen now:
//  * a choice (pattern + count, mix mode, style, palette + colour cycles, background)
//    as from -> to and how far through the morph it is (0..1, eased). Shapes morph by
//    blending their signed distances, so lines melt into the new shape; the rest crossfade.
//  * smoothed values for the rest, and rates already added up into positions.

// carriers: pattern and count morphing from 0 to 1, by t
uniform float a_pat0, a_pat1, a_n0, a_n1, a_t;
uniform float b_pat0, b_pat1, b_n0, b_n1, b_t;
uniform float a_size, a_line, b_size, b_line;   // spacing (px) and line weight, smoothed
uniform vec2 a_pos, b_pos;                      // offsets, smoothed (-1..1 = edge to edge)
uniform float a_turn, b_turn;                   // rotation, radians (Angle + accumulated Spin)
uniform float a_scale, b_scale;                 // zoom: the pattern scaled about its centre, smoothed
uniform float a_bend, b_bend;                   // the spirals' curl, -1..1, eased on a reversal
uniform float a_flow, b_flow;                   // how far the lines have drifted, cycles
uniform float mode0, mode1, mode_t;
uniform float style0, style1, style_t;
uniform float pal0, pal1, cyc0, cyc1, pal_t;
uniform float bg0, bg1, bg_t;
uniform float depth, soft, color_flow;
uniform vec3 tint;                              // the colour parameter, smoothed

const int MIX_OVER = 0, MIX_MULTIPLY = 1, MIX_DIFFERENCE = 2, MIX_MOIRE = 3,
          MIX_PHASE = 4, MIX_WARP = 5, MIX_A = 6, MIX_B = 7;

int pick(float v) { return int(v + 0.5); }

// Pixel relative to a carrier's centre, its clockwise turn undone.
vec2 carrier(vec2 p, vec2 pos, float turn)
{
    vec2 d = p - pos * resolution * 0.5;
    float c = cos(turn), s = sin(turn);
    return vec2(c * d.x + s * d.y, -s * d.x + c * d.y);
}

// A carrier mid-morph: its old and new shapes, and how far between them.
struct Morph
{
    Field f0, f1;
    float t;
};

// q is already divided by the zoom: draw with spacing P * zoom (morphSD).
Morph shapes(vec2 q, float pat0, float pat1, float n0, float n1, float t, float P, float ref, float bend)
{
    Morph m;
    m.f0 = patternField(pick(pat0), q, P, floor(n0 + 0.5), ref, bend);
    m.f1 = patternField(pick(pat1), q, P, floor(n1 + 0.5), ref, bend);
    m.t = t;
    return m;
}

vec2 morphSD(Morph m, float duty, float P, float flow)
{
    vec2 sd = fieldSD(m.f0, duty, P, flow);
    if (m.t > 0.0) sd = mix(sd, fieldSD(m.f1, duty, P, flow), m.t);
    return sd;
}

// The beat between two morphing carriers: each pair of shapes, blended by both morphs.
vec2 morphBeat(Morph a, Morph b, float duty, float flow)
{
    vec2 sd = beatSD(a.f0, b.f0, duty, flow);
    if (a.t > 0.0) sd = mix(sd, beatSD(a.f1, b.f0, duty, flow), a.t);
    if (b.t > 0.0) {
        vec2 sd1 = beatSD(a.f0, b.f1, duty, flow);
        if (a.t > 0.0) sd1 = mix(sd1, beatSD(a.f1, b.f1, duty, flow), a.t);
        sd = mix(sd, sd1, b.t);
    }
    return sd;
}

// Where B pushes A in Warp: round a circle as B's phase goes round.
vec2 push(Field f, float flow)
{
    float w = TAU * (f.ph.x - flow);
    return vec2(sin(w), cos(w));
}

// Coverage of a signed distance in the current style (crossfading while it changes).
float look(vec2 sd)
{
    float c = shade(sd, pick(style0), soft);
    if (style_t > 0.0) c = mix(c, shade(sd, pick(style1), soft), style_t);
    return c;
}

float mixed(int mode, float A, float B, float beat, float shifted)
{
    if (mode == MIX_OVER) return A + B - A * B;
    if (mode == MIX_MULTIPLY) return A * B;
    if (mode == MIX_DIFFERENCE) return abs(A - B);
    if (mode == MIX_MOIRE) return beat;
    if (mode == MIX_PHASE) return shifted;
    if (mode == MIX_B) return B;
    return A;                                                 // A only, and Warp (A is already bent)
}

// Cosine palettes, period 1 so whole colour cycles hide the angle seam of radial patterns.
vec3 palette(int which, float t)
{
    if (which == 1) return 0.5 + 0.5 * cos(TAU * (t + vec3(0.0, 0.33, 0.67)));                          // rainbow
    if (which == 2) return vec3(0.55, 0.5, 0.6) + vec3(0.45, 0.45, 0.4) * cos(TAU * (t + vec3(0.0, 0.25, 0.6)));  // thin film
    if (which == 3) return vec3(0.55, 0.25, 0.08) + vec3(0.45, 0.25, 0.08) * cos(TAU * (t + vec3(0.0, 0.08, 0.12)));  // fire
    if (which == 4) return vec3(0.3, 0.55, 0.75) + vec3(0.3, 0.35, 0.25) * cos(TAU * t);                  // ice
    if (which == 5) return tint * (0.55 + 0.45 * cos(TAU * t));                                     // tinted
    return tint;                                                                                          // solid
}

// Colour by the interference: the palette goes round `cycles` times across each beat
// between A and B. Worked out per pair of shapes and blended, so morphs stay seamless.
vec3 colorOf(int pal, float cycles, Morph a, Morph b)
{
    float k = floor(cycles + 0.5);
    vec3 c00 = palette(pal, k * ((a.f0.ph.x - a_flow) - (b.f0.ph.x - b_flow)) + color_flow);
    vec3 c10 = palette(pal, k * ((a.f1.ph.x - a_flow) - (b.f0.ph.x - b_flow)) + color_flow);
    vec3 c01 = palette(pal, k * ((a.f0.ph.x - a_flow) - (b.f1.ph.x - b_flow)) + color_flow);
    vec3 c11 = palette(pal, k * ((a.f1.ph.x - a_flow) - (b.f1.ph.x - b_flow)) + color_flow);
    return mix(mix(c00, c10, a.t), mix(c01, c11, a.t), b.t);
}

vec4 composite(int bg, vec3 col, float cov)                       // bg: 0 transparent, 1 black, 2 white
{
    if (bg == 0) return vec4(col, cov);
    return vec4(mix(bg == 1 ? vec3(0.0) : vec3(1.0), col, cov), 1.0);
}

void main()
{
    // pixel coordinates: origin at the frame centre, y pointing down
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5;
    float ref = max(resolution.x, resolution.y);
    int m0 = pick(mode0), m1 = pick(mode1);

    Morph b = shapes(carrier(p, b_pos, b_turn) / b_scale, b_pat0, b_pat1, b_n0, b_n1, b_t, b_size, ref, b_bend);

    // Warp bends A's space by B (growing in and out as the mode changes)
    float warp = mix(m0 == MIX_WARP ? 1.0 : 0.0, m1 == MIX_WARP ? 1.0 : 0.0, mode_t);
    vec2 qa = carrier(p, a_pos, a_turn);
    if (warp > 0.0) qa += warp * depth * a_size * a_scale * mix(push(b.f0, b_flow), push(b.f1, b_flow), b.t);
    Morph a = shapes(qa / a_scale, a_pat0, a_pat1, a_n0, a_n1, a_t, a_size, ref, a_bend);

    float A = look(morphSD(a, a_line, a_size * a_scale, a_flow));
    float B = look(morphSD(b, b_line, b_size * b_scale, b_flow));
    float beat = 0.0, shifted = 0.0;
    if (m0 == MIX_MOIRE || m1 == MIX_MOIRE) beat = look(morphBeat(a, b, a_line, a_flow - b_flow));
    if (m0 == MIX_PHASE || m1 == MIX_PHASE) {                 // inside B's lines, A's lines move on by Depth cycles
        Morph s = a;
        s.f0.ph += depth * B;
        s.f1.ph += depth * B;
        shifted = look(morphSD(s, a_line, a_size * a_scale, a_flow));
    }
    float cov = mixed(m0, A, B, beat, shifted);
    if (mode_t > 0.0) cov = mix(cov, mixed(m1, A, B, beat, shifted), mode_t);

    vec3 col = colorOf(pick(pal0), cyc0, a, b);
    if (pal_t > 0.0) col = mix(col, colorOf(pick(pal1), cyc1, a, b), pal_t);

    fragColor = composite(pick(bg0), col, cov);
    if (bg_t > 0.0) fragColor = mix(fragColor, composite(pick(bg1), col, cov), bg_t);
}
