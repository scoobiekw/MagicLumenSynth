// Drop shadow's Spread, across (DropShadow.glsl): r the alpha blurred along x, g the alpha itself,
// b the most alpha along x within the reach.
layout(location = 0) out vec4 spread_across;

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    float sigma = spread_sigma(), sum = 0.0, total = 0.0, most = 0.0;
    int n = spread_reach();
    for (int k = -n; k <= n; k++) {
        float w = gauss(float(k), sigma);
        float a = shifted_alpha(p + ivec2(k, 0));
        sum += w * a;
        total += w;
        most = max(most, a);
    }
    spread_across = vec4(sum / total, shifted_alpha(p), most, 1.0);
}
