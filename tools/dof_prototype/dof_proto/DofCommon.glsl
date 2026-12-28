// THROWAWAY prototype (scoobiekw/MagicLumenSynth#799, tools/dof_profile.py): what every pass of the
// depth of field shares. #803 builds the real one.
//
// Adapted from Stoatworks Labs' (MIT, Copyright (c) 2026 Stoatworks Labs; the permission notice is in
// THIRD_PARTY_NOTICES.md): the gathers below, and here and in tiles.frag and dil_*.frag hyacinth's
// `restored`, tile max and dilate (https://github.com/stoatworks-labs/hyacinth @ 2fce194,
// source/Shaders.cpp; gaffer: https://github.com/stoatworks-labs/gaffer @ 9c7328f).
//
// Methods:  0 gaffer_full  gaffer's one-pass near/same/far gather at full size (MIT, Stoatworks Labs,
//                          source/Shaders.cpp @ 9c7328f), reaching as far as the near plane
//           1 gaffer_half  the same at half size, then laid over the sharp picture
//           2 hyacinth     tile max and dilate, then a gather at half size over prefilters
//                          (Stoatworks Labs, MIT, source/Shaders.cpp @ 2fce194)
//           3 tiles_half   gaffer's gather at half size, reaching only as far as the tiles say
//           4 tiles_full   the same at full size, from the inputs
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform sampler2D in_depth;
uniform int plug_depth;
uniform int kind_depth;

uniform int method;
uniform float taps, blur, focus, levels, blades, blade_curve, iris_rotate, highlights, threshold, power;

const float TILE = 8.0;             // canvas px a tile

void iris_from_params()
{
    irisSet(int(blades + 0.5), blade_curve, radians(iris_rotate));
}

float nearness_at(ivec2 i)          // white near; unwired, everything at the focus
{
    if (plug_depth == 0) return focus;
    i = clamp(i, ivec2(0), ivec2(resolution) - 1);
    return clamp(lumen_scalar(texelFetch(in_depth, i, 0), kind_depth), 0.0, 1.0);
}

float coc_of(float nearness)        // the thin lens: canvas px, signed, positive in front
{
    return blur * resolution.y * (nearness - focus);
}

float coc_max()                     // the largest |CoC| any depth can have
{
    return blur * resolution.y * max(focus, 1.0 - focus);
}

vec4 input_at(ivec2 i)              // the picture, premultiplied linear; off the frame its edge
{
    if (plug_picture == 0) return vec4(0.0);
    i = clamp(i, ivec2(0), ivec2(resolution) - 1);
    return lumen_picture(texelFetch(in_picture, i, 0), kind_picture);
}

// Clipped highlights restored (hyacinth's `restored`, in linear light): what is over Threshold
// grows to 1 + Highlights times as bright at white.
vec4 restored(vec4 c)
{
    float y = max(c.r, max(c.g, c.b));
    float s = clamp((y - threshold) / max(1.0 - threshold, 1e-3), 0.0, 1.0);
    return vec4(c.rgb * (1.0 + highlights * s * s), c.a);
}

vec3 to_power(vec3 c) { return power == 1.0 ? c : pow(max(c, vec3(0.0)), vec3(power)); }
vec3 from_power(vec3 c) { return power == 1.0 ? c : pow(max(c, vec3(0.0)), vec3(1.0 / power)); }
