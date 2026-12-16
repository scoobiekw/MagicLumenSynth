// Magic Moire Studio patterns as phase fields, and how two layers blend: shared by the
// app's GPU renderers (blend.py) and the Resolume plugins.
//
// Each of the app's 17 patterns (moire_studio.render_pattern) is one to three sets of
// lines. A set of lines is a phase: a number that goes up by 1 from one line to the
// next, so fract(phase) says where a pixel sits between lines. Keeping the phases
// (rather than only the drawn picture) is what lets the Synth plugin shift lines,
// beat two patterns against each other and colour by the interference.
//
// Drawing a field gives a signed distance in pixels (+ inside a line, - outside) and
// the pixels per cycle there, so edges can be hard, soft, outlined or glowing.
// Solid style with no softness is exactly the app's anti-aliased coverage.
//
// Geometry contract (as in the app): +x right, +y down, + angle turns clockwise,
// spacing P in output pixels. q is the pixel relative to the pattern centre, already
// rotated (and divided by the zoom: draw the field with spacing P * zoom, so dots
// measure their edges in output pixels). CMake puts this file in front of each plugin's .frag.

const float TAU = 6.28318530718;

const int SHAPE_LINES = 0;     // union of the line sets
const int SHAPE_CHECKER = 1;   // two line sets, XOR
const int SHAPE_DOTS = 2;      // square lattice of dots
const int SHAPE_HEX_DOTS = 3;  // hex lattice of dots

struct Field
{
    vec3 ph;        // up to three line sets
    int sets;       // how many of ph are used
    int shape;
    float duty;     // line weight multiplier for each set (grids draw thinner lines)
};

Field field(vec3 ph, int sets, int shape, float duty)
{
    Field f;
    f.ph = ph;
    f.sets = sets;
    f.shape = shape;
    f.duty = duty;
    return f;
}

float rotx(vec2 q, float deg)
{
    float a = radians(deg);
    return q.x * cos(a) + q.y * sin(a);
}

// The pattern's phases at q. kind: index into moire_studio.PATTERNS. bend: the spirals'
// curl, -1..1 (blend.bend_at): +1 bends the arms clockwise going out, 0 straightens them.
Field patternField(int kind, vec2 q, float P, float n, float ref, float bend)
{
    float x = q.x, y = q.y;
    float r = length(q);
    float th = atan(y, x);
    if (kind == 0) return field(vec3(x / P, 0, 0), 1, SHAPE_LINES, 1.0);                                       // lines
    if (kind == 1) return field(vec3((y + P * 1.5 * sin(x / (P * 4.0))) / P, 0, 0), 1, SHAPE_LINES, 1.0);      // wavy lines
    if (kind == 2) return field(vec3(r / P, 0, 0), 1, SHAPE_LINES, 1.0);                                       // circles
    if (kind == 3) return field(vec3(r * r / (P * ref), 0, 0), 1, SHAPE_LINES, 1.0);                           // zone plate
    if (kind == 4) return field(vec3(th / TAU * n, 0, 0), 1, SHAPE_LINES, 1.0);                                // radial
    if (kind == 5) return field(vec3(bend * r / P - n * th / TAU, 0, 0), 1, SHAPE_LINES, 1.0);                 // spiral
    if (kind == 6) return field(vec3(bend * log(r + 1.0) * (ref / (8.0 * P)) - n * th / TAU, 0, 0), 1, SHAPE_LINES, 1.0);  // log spiral
    if (kind == 7) return field(vec3(r / P, th / TAU * n, 0), 2, SHAPE_LINES, 0.5);                            // polar grid
    if (kind == 8) return field(vec3(x / P, y / P, 0), 2, SHAPE_LINES, 0.5);                                   // square grid
    if (kind == 9) return field(vec3(rotx(q, 0.0), rotx(q, 60.0), rotx(q, 120.0)) / P, 3, SHAPE_LINES, 0.4);   // triangle grid
    if (kind == 10) return field(vec3(x / P, y / P, 0), 2, SHAPE_CHECKER, 1.0);                                // checkerboard
    if (kind == 11) return field(vec3(x / P, y / P, 0), 2, SHAPE_DOTS, 1.0);                                   // dot grid (square)
    if (kind == 12) return field(vec3(x / P, y / (P * sqrt(3.0)), 0), 2, SHAPE_HEX_DOTS, 1.0);                 // dot grid (hex)
    if (kind == 13) return field(vec3(max(abs(x), abs(y)) / P, 0, 0), 1, SHAPE_LINES, 1.0);                    // concentric squares
    if (kind == 14) return field(vec3((abs(x) + abs(y)) / P, 0, 0), 1, SHAPE_LINES, 1.0);                      // concentric diamonds
    if (kind == 15) {                                                                                          // concentric hexagons
        float m = max(max(abs(rotx(q, 0.0)), abs(rotx(q, 60.0))), abs(rotx(q, 120.0)));
        return field(vec3(m / P, 0, 0), 1, SHAPE_LINES, 1.0);
    }
    return field(vec3(x * y / (P * ref / 8.0), 0, 0), 1, SHAPE_LINES, 1.0);                                    // hyperbolic
}

// Distance to the nearest line of one set: x = signed px (+ inside), y = px per cycle.
// Lines sit where fract(ph) is within duty/2 of 0 (app: stripes()).
vec2 lineSD(float ph, float duty)
{
    vec2 g = vec2(dFdx(ph), dFdy(ph));
    g -= floor(g + 0.5);                              // phase wraps (e.g. atan seam) aren't edges
    float w = clamp(length(g), 1e-6, 0.5);            // cycles per px
    float dist = abs(fract(ph + 0.5) - 0.5);
    return vec2((duty * 0.5 - dist) / w, 1.0 / w);
}

// Signed distance of a whole field, with every set moved on by `flow` cycles.
vec2 fieldSD(Field f, float duty, float P, float flow)
{
    vec3 ph = f.ph - flow;
    if (f.shape == SHAPE_CHECKER) {
        vec2 a = lineSD(ph.x, 0.5), b = lineSD(ph.y, 0.5);
        return vec2(min(max(a.x, b.x), -min(a.x, b.x)), min(a.y, b.y));   // in exactly one
    }
    if (f.shape == SHAPE_DOTS) {
        vec2 c = (fract(ph.xy + 0.5) - 0.5) * P;
        return vec2(duty * 0.5 * P - length(c), P);
    }
    if (f.shape == SHAPE_HEX_DOTS) {
        vec2 cell = vec2(P, P * sqrt(3.0));
        float d1 = length((fract(ph.xy + 0.5) - 0.5) * cell);
        float d2 = length((fract(ph.xy) - 0.5) * cell);
        return vec2(duty * 0.5 * P - min(d1, d2), P);
    }
    vec2 sd = lineSD(ph.x, duty * f.duty);
    if (f.sets > 1) { vec2 s = lineSD(ph.y, duty * f.duty); sd = vec2(max(sd.x, s.x), min(sd.y, s.y)); }
    if (f.sets > 2) { vec2 s = lineSD(ph.z, duty * f.duty); sd = vec2(max(sd.x, s.x), min(sd.y, s.y)); }
    return sd;
}

// The beat between two fields: lines where their phases agree, set by set. This is the
// moire itself, without the fine lines that make it.
vec2 beatSD(Field a, Field b, float duty, float flow)
{
    vec3 ph = a.ph - b.ph - flow;
    int sets = min(a.sets, b.sets);
    vec2 sd = lineSD(ph.x, duty);
    if (sets > 1) { vec2 s = lineSD(ph.y, duty); sd = vec2(max(sd.x, s.x), min(sd.y, s.y)); }
    if (sets > 2) { vec2 s = lineSD(ph.z, duty); sd = vec2(max(sd.x, s.x), min(sd.y, s.y)); }
    return sd;
}

// Layer B (colour colB, coverage ab) over layer A (straight colour colA, coverage aa), as
// blend.blend_np: the W3C blend function where they overlap, then source-over. mode: index
// into blend.MODES (alpha, add, difference, difference_inverted, xor, intersect).
// Returns premultiplied colour and alpha.
vec4 blendLayers(vec3 colA, float aa, vec3 colB, float ab, int mode)
{
    if (mode == 4)                                                    // mask XOR
        return vec4(colA * aa * (1.0 - ab) + colB * ab * (1.0 - aa), aa * (1.0 - ab) + ab * (1.0 - aa));
    if (mode == 5)                                                    // mask intersect
        return vec4(colB * aa * ab, aa * ab);
    vec3 bl;
    if (mode == 1) bl = min(colA + colB, vec3(1.0));
    else if (mode == 2) bl = abs(colA - colB);
    else if (mode == 3) bl = vec3(1.0) - abs(colA - colB);
    else bl = colB;
    vec3 cr = (1.0 - aa) * colB + aa * bl;
    return vec4(ab * cr + (1.0 - ab) * aa * colA, ab + aa * (1.0 - ab));
}

// Coverage (0..1) of a signed distance. style: 0 solid, 1 outline, 2 glow, 3 neon.
// soft 0..1: solid edges go from a hard 1 px to fading across half a cycle; outlines
// thicken with them; glow and neon keep a sharp core and their light reaches further.
float shade(vec2 sd, int style, float soft)
{
    float edge = max(1.0, soft * 0.5 * sd.y);                 // px over which an edge fades
    float solid = clamp(sd.x / edge + 0.5, 0.0, 1.0);
    if (style == 0) return solid;
    float outline = clamp(1.0 + 0.5 * edge - abs(sd.x), 0.0, 1.0);    // a thin line on each edge
    float reach = max(1.0, (0.05 + 0.45 * soft) * sd.y);              // glow falloff, px
    if (style == 1) return outline;
    if (style == 2) return max(clamp(sd.x + 0.5, 0.0, 1.0), 0.6 * exp(min(sd.x, 0.0) / reach));  // sharp core
    return max(outline, 0.6 * exp(-abs(sd.x) / reach));
}
