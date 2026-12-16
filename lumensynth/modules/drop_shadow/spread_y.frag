// Drop shadow's Spread, down (DropShadow.glsl): the blur finished and taken as a share of the most
// alpha within the reach (a square round here: so a shape at alpha 0.3 grows at 0.3, and grows as
// far as an opaque one), then cut at SPREAD_CUT with a ramp a pixel wide (in log terms: the blur's
// tail falls by SPREAD_SLOPE / sigma a pixel there), so the grown edge is antialiased; never less
// than the alpha itself.
layout(location = 0) out vec4 grown;

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    float sigma = spread_sigma(), sum = 0.0, total = 0.0, most = 0.0;
    int n = spread_reach();
    for (int k = -n; k <= n; k++) {
        float w = gauss(float(k), sigma);
        vec4 across = target_at(pass_spread_x, p + ivec2(0, k));
        sum += w * across.r;
        total += w;
        most = max(most, across.b);
    }
    float share = sum / total / max(most, 1e-6);
    float cut = clamp(0.5 + (log(max(share, 1e-9)) - log(SPREAD_CUT)) * sigma / SPREAD_SLOPE, 0.0, 1.0);
    grown = vec4(max(cut * most, texelFetch(pass_spread_x, p, 0).g), 0.0, 0.0, 1.0);
}
