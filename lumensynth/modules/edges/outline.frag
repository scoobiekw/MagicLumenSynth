// Edges' Outline (scoobiekw/MagicLumenSynth#293): the nearest line to every pixel, by jump flooding
// (Rong and Tan's), in runs (pass_index) into one target:
//   0      the seeds: each pixel with a line as Edges draws it (edge_line, after threshold and
//          Steady: at least half covered) holds (its position in px, its line's direction, 1);
//          the others (0, 0, 0, 0)
//   1 ..   each run looks a step away in the 8 directions (and here) and keeps the nearest seed
//          seen; the steps halve from half the canvas's longer side (rounded up to a power of
//          two) down to 1, so after them every pixel holds the nearest seed, give or take a
//          pixel. The manifest's 1 + 14 runs cover canvases up to 16384 px; runs past step 1 copy
//          through.
// edges.frag turns it into the Outline wire. The direction is the line's, in turns: 0 along the
// canvas's x, 0.25 up it (0 .. 0.5: a line has no way round).
layout(location = 0) out vec4 nearest;


float direction(vec2 gradient)      // the line's, across its gradient, in turns 0 .. 0.5
{
    float a = length(gradient) > 1e-6 ? atan(gradient.y, gradient.x) : 0.0;     // atan(0, 0) is undefined
    float t = a / 6.28318531 + 0.25;
    return t - 0.5 * floor(t / 0.5);
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    if (pass_index == 0) {
        vec2 gradient;
        float line, reach, response;
        bool wire;
        edge_line(p, line, gradient, response, reach, wire);
        nearest = line >= 0.5 ? vec4(p, direction(gradient), 1.0) : vec4(0.0);
        return;
    }
    ivec2 here = ivec2(p), size = ivec2(resolution);
    vec4 best = texelFetch(pass_outline, here, 0);
    int steps = int(ceil(log2(float(max(size.x, size.y))))), e = steps - pass_index;   // first: 2^(steps - 1)
    if (e < 0) {
        nearest = best;
        return;
    }
    int step_px = 1 << e;
    float best_d = best.a > 0.0 ? distance(best.xy, p) : 1e30;
    for (int y = -1; y <= 1; y++)
        for (int x = -1; x <= 1; x++) {
            ivec2 q = here + ivec2(x, y) * step_px;
            if ((x == 0 && y == 0) || any(lessThan(q, ivec2(0))) || any(greaterThanEqual(q, size))) continue;
            vec4 s = texelFetch(pass_outline, q, 0);
            if (s.a > 0.0) {
                float d = distance(s.xy, p);
                if (d < best_d) {
                    best_d = d;
                    best = s;
                }
            }
        }
    nearest = best;
}
