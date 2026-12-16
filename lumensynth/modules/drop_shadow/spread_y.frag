// Drop shadow's Spread, down (DropShadow.glsl): the blur finished; the blurred coverage cut at
// SPREAD_CUT with a ramp a pixel wide (in log terms: the blur's tail falls by SPREAD_SLOPE /
// sigma a pixel there), so the grown edge is antialiased, at the blurred alpha's share of the
// coverage (the shape's mean alpha near here); never less than the alpha itself.
layout(location = 0) out vec4 grown;

void main()
{
    vec2 b = linear_gauss(pass_spread_x, gl_FragCoord.xy, vec2(0.0, 1.0), spread_sigma(), spread_reach());
    float cut = clamp(0.5 + (log(max(b.g, 1e-9)) - log(SPREAD_CUT)) * spread_sigma() / SPREAD_SLOPE, 0.0, 1.0);
    float mean = b.g > 1e-7 ? clamp(b.r / b.g, 0.0, 1.0) : 0.0;
    grown = vec4(max(cut * mean, texelFetch(pass_shape, ivec2(gl_FragCoord.xy), 0).r), 0.0, 0.0, 1.0);
}
