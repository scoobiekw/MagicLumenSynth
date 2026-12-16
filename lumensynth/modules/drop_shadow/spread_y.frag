// Drop shadow's Spread, down (DropShadow.glsl): the blur finished, then cut at SPREAD_CUT with a
// ramp a pixel wide (in log terms: the blur's tail falls by SPREAD_SLOPE / sigma a pixel there),
// so the grown shape's edge is antialiased; never less than the alpha itself.
layout(location = 0) out vec4 grown;

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    float sigma = spread_sigma(), sum = 0.0, total = 0.0;
    int n = spread_reach();
    for (int k = -n; k <= n; k++) {
        float w = gauss(float(k), sigma);
        sum += w * target_r(pass_spread_x, p + ivec2(0, k));
        total += w;
    }
    float a = sum / total;
    float cut = clamp(0.5 + (log(max(a, 1e-9)) - log(SPREAD_CUT)) * sigma / SPREAD_SLOPE, 0.0, 1.0);
    grown = vec4(max(cut, texelFetch(pass_spread_x, p, 0).g), 0.0, 0.0, 1.0);
}
