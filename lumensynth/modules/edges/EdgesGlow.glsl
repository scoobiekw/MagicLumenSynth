// Edges' Glow: one direction of its Gaussian (sigma glow_radius / 3, so it reaches glow_radius px).
// Every px is weighed, in pairs with one bilinear read for two (as Blur.glsl's linear_gauss), so a
// thin line's halo is smooth at any radius.
float glow_gauss(float d, float sigma)
{
    return exp(-0.5 * d * d / (sigma * sigma));
}

vec4 glow_blur(sampler2D lit, vec2 dir)
{
    float sigma = max(glow_radius / 3.0, 0.34), total = 1.0;
    vec4 sum = texture(lit, gl_FragCoord.xy / resolution);
    int reach = int(ceil(glow_radius));
    for (int k = 1; k <= reach; k += 2) {
        float near = glow_gauss(float(k), sigma), far = glow_gauss(float(k + 1), sigma), w = near + far;
        vec2 o = (float(k) + far / w) * dir;
        sum += w * (texture(lit, (gl_FragCoord.xy + o) / resolution) + texture(lit, (gl_FragCoord.xy - o) / resolution));
        total += 2.0 * w;
    }
    return sum / total;
}
