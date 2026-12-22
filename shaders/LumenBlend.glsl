// MagicLumenSynth's own separable blend modes (#811), at the end of the mode list the Mixer and the
// Compositor share (blends.SHARED): after Magic Moire Studio's six (blend.MODES, which
// MoireField.glsl's blendLayers() takes), the mask modes (LumenMask.glsl) and the 50 modes, which
// keep their numbers. Both include this file after MoireField.glsl and LumenMask.glsl. lumensynth/blends.py is the
// reference.
//
//   multiply   A x B                 screen    A + B - A x B
//   subtract   A - B, clamped at 0   divide    A / B, clamped at 1; B 0: 1 where A > 0, else 0
//   overlay    2AB where A <= 0.5, else 1 - 2(1 - A)(1 - B)
//   lighten    max(A, B)             darken    min(A, B)
//
// Each is the W3C compositing model's, as blendLayers() does add and difference: the blend of the
// straight colours mixed in where the sides overlap, composited source-over.
const int LUMEN_BLEND_FIRST = 13;           // blends.FIRST

bool lumen_is_blend(int mode)
{
    return mode >= LUMEN_BLEND_FIRST && mode < LUMEN_BLEND_FIRST + 7;
}

// a and b clamped to 0..1 first, as blendLayers() clamps Add: linear light past 1 (a glow) would
// turn screen and overlay dark or negative.
vec3 lumen_blend_function(vec3 a, vec3 b, int m)
{
    a = clamp(a, 0.0, 1.0);
    b = clamp(b, 0.0, 1.0);
    if (m == 0) return a * b;
    if (m == 1) return a + b - a * b;
    if (m == 2) return max(a - b, vec3(0.0));
    if (m == 3)                                     // no NaN where B is 0: A's light or none
        return mix(step(vec3(1e-30), a), min(a / max(b, vec3(1e-30)), vec3(1.0)), step(vec3(1e-30), b));
    if (m == 4) return mix(1.0 - 2.0 * (1.0 - a) * (1.0 - b), 2.0 * a * b, step(a, vec3(0.5)));
    if (m == 5) return max(a, b);
    return min(a, b);
}

// colA and colB straight, aa and ab their coverage: premultiplied, as blendLayers() returns.
vec4 lumen_blend(vec3 colA, float aa, vec3 colB, float ab, int mode)
{
    vec3 cr = (1.0 - aa) * colB + aa * lumen_blend_function(colA, colB, mode - LUMEN_BLEND_FIRST);
    return vec4(ab * cr + (1.0 - ab) * aa * colA, ab + aa * (1.0 - ab));
}
