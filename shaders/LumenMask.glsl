// MagicLumenSynth's own blend modes (#530), numbered after Magic Moire Studio's six (blend.MODES,
// which MoireField.glsl's blendLayers() takes), so those six stay exactly as they are: a picture
// on top masks the picture beneath it. Magic Moire Studio has no such modes; the Mixer and the
// Compositor include this file after MoireField.glsl. lumensynth/masks.py is the reference.
//
//   mask                 the top's alpha keeps what is beneath
//   mask_inverted        ... cuts it out
//   luma_mask            the top's brightness (Rec.709 luminance, linear light) keeps it
//   luma_mask_inverted   ... cuts it out
//
// The top's colour isn't drawn: only what is beneath shows, scaled.
const int LUMEN_MASK_FIRST = 6;                             // len(blend.MODES): masks.FIRST
const vec3 LUMEN_MASK_LUMA = vec3(0.2126, 0.7152, 0.0722);  // Rec.709

bool lumen_is_mask(int mode)
{
    return mode >= LUMEN_MASK_FIRST && mode < LUMEN_MASK_FIRST + 4;
}

// below and top premultiplied; strength 0..1: 0 leaves below as it is, 1 masks it fully.
// Premultiplied, the top's luminance is already its straight luminance x its alpha.
vec4 lumen_mask(vec4 below, vec4 top, float strength, int mode)
{
    int m = mode - LUMEN_MASK_FIRST;
    float keep = m < 2 ? top.a : clamp(dot(top.rgb, LUMEN_MASK_LUMA), 0.0, 1.0);
    if (m == 1 || m == 3) keep = 1.0 - keep;
    return below * (1.0 - strength * (1.0 - keep));
}
