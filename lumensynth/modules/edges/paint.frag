// Edges' Paint (scoobiekw/MagicLumenSynth#292): an anisotropic Kuwahara filter (Kyprianidis, Kang and
// Döllner, with Kyprianidis's polynomial sector weights) of the input, `paint` px in radius. Each
// pixel looks over an ellipse stretched along the edge flow (pass_tensor) by its anisotropy, split
// into 8 overlapping sectors; it takes the sectors' means, weighted towards the flattest (least
// variance, sharpness Q), so areas flatten into patches while an edge, which no sector straddles,
// stays sharp. In sRGB-encoded values (as the eye weighs differences), premultiplied, so light over
// 1 is clipped to 1; out linear.
// Samples are taken every paint / SAMPLES_ACROSS px (bilinear), so its cost doesn't grow with it.
layout(location = 0) out vec4 painted;

const float Q = 8.0;                // how strongly the flattest sector wins
const float ZETA = 0.33, ETA = 1.0; // the sectors' overlap and curve (unit disc)
const float SAMPLES_ACROSS = 4.0;   // samples per radius along the ellipse's long axis, at most

vec3 decode(vec3 c)                 // sRGB's transfer, undone
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec4 encoded(vec4 v)
{
    return vec4(lumen_encode_srgb(max(v.rgb, 0.0)), v.a);
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec2 gradient, tangent;
    float anisotropy;
    flow_at(p, gradient, tangent, anisotropy);
    float r = max(paint, 0.5);
    float a = r * (1.0 + anisotropy), b = r / (1.0 + anisotropy);       // along, across the flow
    float stride = max(a / SAMPLES_ACROSS, 1.0);
    vec4 m[8];
    vec3 s[8];
    for (int k = 0; k < 8; k++) {
        m[k] = vec4(0.0);
        s[k] = vec3(0.0);
    }
    float weight_sum[8];
    for (int k = 0; k < 8; k++) weight_sum[k] = 0.0;
    int n = int(ceil(a / stride));
    for (int j = -n; j <= n; j++) {
        for (int i = -n; i <= n; i++) {
            vec2 d = vec2(i, j) * stride;
            vec2 v = vec2(dot(d, tangent) / a, dot(d, gradient) / b);     // in the unit disc
            float rr = dot(v, v);
            if (rr > 1.0) continue;
            vec4 c = encoded(input_at(p + d));
            float w[8];
            float sum = 0.0;
            for (int half_ = 0; half_ < 2; half_++) {
                vec2 u = half_ == 0 ? v : 0.70710678 * vec2(v.x - v.y, v.x + v.y);
                float vxx = ZETA - ETA * u.x * u.x, vyy = ZETA - ETA * u.y * u.y;
                float z0 = max(0.0, u.y + vxx), z1 = max(0.0, -u.x + vyy);
                float z2 = max(0.0, -u.y + vxx), z3 = max(0.0, u.x + vyy);
                w[half_ + 0] = z0 * z0; w[half_ + 2] = z1 * z1; w[half_ + 4] = z2 * z2; w[half_ + 6] = z3 * z3;
                sum += z0 * z0 + z1 * z1 + z2 * z2 + z3 * z3;
            }
            float g = exp(-2.0 * rr) / max(sum, 1e-6);
            for (int k = 0; k < 8; k++) {
                float wk = w[k] * g;
                m[k] += c * wk;
                s[k] += c.rgb * c.rgb * wk;
                weight_sum[k] += wk;
            }
        }
    }
    vec4 out_ = vec4(0.0);
    float total = 0.0;
    for (int k = 0; k < 8; k++) {
        if (weight_sum[k] <= 0.0) continue;
        vec4 mean = m[k] / weight_sum[k];
        vec3 variance = abs(s[k] / weight_sum[k] - mean.rgb * mean.rgb);
        float sigma = sqrt(variance.r + variance.g + variance.b);
        float alpha = 1.0 / (1.0 + pow(255.0 * sigma, Q));
        out_ += alpha * mean;
        total += alpha;
    }
    vec4 v = total > 0.0 ? out_ / total : encoded(input_at(p));
    painted = vec4(decode(max(v.rgb, 0.0)), v.a);
}
