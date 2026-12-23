// Paint: a picture flattened into painterly patches whose outlines stay sharp, by an anisotropic
// Kuwahara filter steered along the picture's edge flow (Kyprianidis, Kang and Döllner, with
// Kyprianidis's polynomial sector weights). One copy for the modules that paint: Edges (its Paint,
// and the edge flow its Flow DoG follows: scoobiekw/MagicLumenSynth#292) and Watercolour (its
// Painted wash: scoobiekw/MagicLumenSynth#875).
//
// It comes after LumenKey.glsl (the luma) and after the module's own definition of what it paints:
//   vec4 paint_source(vec2 q)      the picture at q, read between pixels, linear and premultiplied
// Places (q, p) are in the px of the target the pass draws into, as gl_FragCoord, and sizes are
// taken from the tensor's texture, so a module may paint at any size (Watercolour at half).
// A module's passes call, in this order:
//   paint_structure(p)                 the structure tensor (E, F, G) = (gx^2, gx gy, gy^2) of the
//                                      source's luma (sRGB-encoded, Rec.709), the gradient by
//                                      Sobel's 3x3 taps 1 px apart (a step of 1 in luma reads 1)
//   paint_smooth(tensor, p, step)      that blurred one way by a Gaussian of sigma PAINT_TENSOR_SIGMA
//                                      px: across (step 1, 0), then down (0, 1), so neighbouring
//                                      pixels agree on which way an edge runs
//   paint_filter(tensor, p, radius)    the painted picture, from the smoothed tensor
// and anything else that follows the flow reads it with paint_flow().

const float PAINT_TENSOR_SIGMA = 2.0;
const float PAINT_Q = 8.0;                      // how strongly the flattest sector wins
const float PAINT_ZETA = 0.33, PAINT_ETA = 1.0; // the sectors' overlap and curve (unit disc)
const float PAINT_SAMPLES_ACROSS = 4.0;         // samples per radius along the ellipse's long axis, at most

float paint_luma(vec2 q)
{
    return lumen_key_luminance(lumen_encode_srgb(paint_source(q).rgb));
}

vec4 paint_structure(vec2 p)
{
    float a = paint_luma(p + vec2(-1, 1)), b = paint_luma(p + vec2(0, 1)), c = paint_luma(p + vec2(1, 1));
    float d = paint_luma(p + vec2(-1, 0)), f = paint_luma(p + vec2(1, 0));
    float g = paint_luma(p + vec2(-1, -1)), k = paint_luma(p + vec2(0, -1)), m = paint_luma(p + vec2(1, -1));
    vec2 grad = vec2((c + 2.0 * f + m) - (a + 2.0 * d + g), (a + 2.0 * b + c) - (g + 2.0 * k + m)) * 0.25;
    return vec4(grad.x * grad.x, grad.x * grad.y, grad.y * grad.y, 1.0);
}

vec4 paint_smooth(sampler2D tensor, vec2 p, vec2 step)
{
    ivec2 last = textureSize(tensor, 0) - 1;
    vec3 sum = vec3(0.0);
    float weights = 0.0;
    for (int i = -6; i <= 6; i++) {
        float w = exp(-0.5 * float(i * i) / (PAINT_TENSOR_SIGMA * PAINT_TENSOR_SIGMA));
        sum += w * texelFetch(tensor, clamp(ivec2(p + step * float(i)), ivec2(0), last), 0).rgb;
        weights += w;
    }
    return vec4(sum / weights, 1.0);
}

// The edge flow at uv (0..1 over the tensor's texture): the smoothed structure tensor's directions.
// gradient: across the edge (unsigned: the tensor has no sign); tangent: along it; anisotropy
// 0 (no direction) .. 1 (a clean edge).
void paint_flow(sampler2D tensor, vec2 uv, out vec2 gradient, out vec2 tangent, out float anisotropy)
{
    vec3 t = texture(tensor, uv).rgb;
    float e = t.x, f = t.y, g = t.z;
    float root = sqrt((e - g) * (e - g) + 4.0 * f * f);
    float angle = 0.5 * atan(2.0 * f, e - g + 1e-12);
    gradient = vec2(cos(angle), sin(angle));
    tangent = vec2(-gradient.y, gradient.x);
    anisotropy = root / max(e + g, 1e-6);
}

vec3 paint_decode(vec3 c)           // sRGB's transfer, undone
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec4 paint_encoded(vec4 v)
{
    return vec4(lumen_encode_srgb(max(v.rgb, 0.0)), v.a);
}

// The source painted, `radius` px (at least 0.5). Each pixel looks over an ellipse stretched along
// the edge flow by its anisotropy, split into 8 overlapping sectors; it takes the sectors' means,
// weighted towards the flattest (least variance, sharpness PAINT_Q), so areas flatten into patches
// while an edge, which no sector straddles, stays sharp. In sRGB-encoded values (as the eye weighs
// differences), premultiplied, so light over 1 is clipped to 1; out linear.
// Samples are taken every radius / PAINT_SAMPLES_ACROSS px, so its cost doesn't grow with the radius.
vec4 paint_filter(sampler2D tensor, vec2 p, float radius)
{
    vec2 gradient, tangent;
    float anisotropy;
    paint_flow(tensor, p / vec2(textureSize(tensor, 0)), gradient, tangent, anisotropy);
    float r = max(radius, 0.5);
    float a = r * (1.0 + anisotropy), b = r / (1.0 + anisotropy);       // along, across the flow
    float stride = max(a / PAINT_SAMPLES_ACROSS, 1.0);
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
            vec4 c = paint_encoded(paint_source(p + d));
            float w[8];
            float sum = 0.0;
            for (int half_ = 0; half_ < 2; half_++) {
                vec2 u = half_ == 0 ? v : 0.70710678 * vec2(v.x - v.y, v.x + v.y);
                float vxx = PAINT_ZETA - PAINT_ETA * u.x * u.x, vyy = PAINT_ZETA - PAINT_ETA * u.y * u.y;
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
        float alpha = 1.0 / (1.0 + pow(255.0 * sigma, PAINT_Q));
        out_ += alpha * mean;
        total += alpha;
    }
    vec4 v = total > 0.0 ? out_ / total : paint_encoded(paint_source(p));
    return vec4(paint_decode(max(v.rgb, 0.0)), v.a);
}
