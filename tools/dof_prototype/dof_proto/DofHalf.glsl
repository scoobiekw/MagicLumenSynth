// THROWAWAY (#799): what the half-size gather reads. Lengths are in the half pass's pixels.

// A sample standing for `area` px^2 is read from the prefilter whose texel is nearest its share
// (the stand-in for mipmaps: hyacinth's lod, tilter's box copies).
vec4 tap_colour(vec2 p, float area)
{
    vec2 uv = p / vec2(textureSize(pass_pre2, 0));
    int level = int(clamp(floor(0.5 * log2(max(area, 1.0)) - 0.5 + 0.5), 0.0, levels - 1.0));
    if (level == 1) return texture(pass_pre4, uv);
    if (level >= 2) return texture(pass_pre8, uv);
    return texture(pass_pre2, uv);
}

float tap_coc(vec2 p)               // half px
{
    ivec2 size = textureSize(pass_coc2, 0);
    return 0.5 * texelFetch(pass_coc2, clamp(ivec2(p), ivec2(0), size - 1), 0).r;
}

float tile_reach(vec2 p)            // half px
{
    ivec2 size = textureSize(pass_dil, 0);
    return 0.5 * texelFetch(pass_dil, clamp(ivec2(p * 2.0 / TILE), ivec2(0), size - 1), 0).r;
}
