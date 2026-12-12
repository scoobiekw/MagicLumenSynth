// Edges' Canny (scoobiekw/MagicLumenSynth#292), in runs (pass_index) into one target:
//   0     the luma (of the painted picture with Paint) blurred by a Gaussian of sigma
//         max(smoothing, 1) px (5x5 taps sigma apart): (luma, 0, 0, 0)
//   1     its gradient by Sobel's 3x3 taps 1 px apart, scaled so a step of 1 reads 1 after the
//         blur: (magnitude, 0, gx, gy), the gradient toward the light
//   2     non-maximum suppression: a pixel keeps its magnitude only if no neighbour along the
//         gradient (read between pixels) is stronger, the one on the light side winning a tie
//         (so a line is one pixel wide); its state is strong (1) at threshold or over, weak (0.5)
//         at half of it or over, else 0: (magnitude kept, state, gx, gy)
//   3 ..  hysteresis: a weak pixel within JOIN px of a strong one becomes strong, so in the
//         manifest's repeat less 3 runs (24) a weak stretch joined to a strong edge is kept up to
//         48 px along; edges.frag draws only the strong.
layout(location = 0) out vec4 canny;

const int JOIN = 2;                 // px: how near a strong pixel a weak one must be to join it (2, not
                                    // 1: suppression leaves a px gap where edges meet at a corner)

float blurred_luma(vec2 p, float sigma)
{
    float sum = 0.0, weights = 0.0;
    for (int y = -2; y <= 2; y++)
        for (int x = -2; x <= 2; x++) {
            vec2 o = vec2(x, y);
            float w = exp(-0.5 * dot(o, o));
            sum += w * luma(source_at(p + o * sigma));
            weights += w;
        }
    return sum / weights;
}

vec4 at(ivec2 i)
{
    return texelFetch(pass_canny, clamp(i, ivec2(0), ivec2(resolution) - 1), 0);
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    ivec2 i = ivec2(p);
    float sigma = max(smoothing, 1.0);
    if (pass_index == 0) {
        canny = vec4(blurred_luma(p, sigma), 0.0, 0.0, 1.0);
    } else if (pass_index == 1) {
        float a = at(i + ivec2(-1, 1)).r, b = at(i + ivec2(0, 1)).r, c = at(i + ivec2(1, 1)).r;
        float d = at(i + ivec2(-1, 0)).r, f = at(i + ivec2(1, 0)).r;
        float g = at(i + ivec2(-1, -1)).r, k = at(i + ivec2(0, -1)).r, m = at(i + ivec2(1, -1)).r;
        vec2 grad = vec2((c + 2.0 * f + m) - (a + 2.0 * d + g), (a + 2.0 * b + c) - (g + 2.0 * k + m)) * 0.25;
        grad /= normal_cdf(0.5 / sigma) - normal_cdf(-1.5 / sigma);     // a blurred step of 1 peaks at 1
        canny = vec4(length(grad), 0.0, grad);
    } else if (pass_index == 2) {
        vec4 here = at(i);
        vec2 n = length(here.ba) > 1e-6 ? normalize(here.ba) : vec2(0.0);
        float light = texture(pass_canny, (p + n) / resolution).r, dark = texture(pass_canny, (p - n) / resolution).r;
        bool ridge = here.r > 0.0 && here.r >= light && here.r > dark;
        float kept = ridge ? here.r : 0.0;
        float state = kept >= threshold ? 1.0 : kept >= 0.5 * threshold ? 0.5 : 0.0;
        canny = vec4(kept, state, here.ba);
    } else {
        vec4 here = at(i);
        if (here.g == 0.5) {
            for (int y = -JOIN; y <= JOIN; y++)
                for (int x = -JOIN; x <= JOIN; x++)
                    if (at(i + ivec2(x, y)).g == 1.0) here.g = 1.0;
        }
        canny = here;
    }
}
