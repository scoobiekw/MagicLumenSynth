// Drop shadow's Blur, across (DropShadow.glsl): the shape (Spread's, or the alpha) blurred along x.
layout(location = 0) out vec4 blurred_across;

float shape(ivec2 i)
{
    return spread > 0.0 ? target_at(pass_spread_y, i).r : shifted_alpha(i);
}

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    float sigma = blur_sigma(), sum = 0.0, total = 0.0;
    int n = blur_reach();
    for (int k = -n; k <= n; k++) {
        float w = gauss(float(k), sigma);
        sum += w * shape(p + ivec2(k, 0));
        total += w;
    }
    blurred_across = vec4(sum / total, 0.0, 0.0, 1.0);
}
