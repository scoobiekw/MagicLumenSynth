// THROWAWAY (#799): what the full-size gather reads, from the inputs themselves. Lengths are canvas px.

vec4 tap_colour(vec2 p, float area)
{
    return restored(input_at(ivec2(floor(p))));
}

float tap_coc(vec2 p)
{
    return coc_of(nearness_at(ivec2(floor(p))));
}

float tile_reach(vec2 p)
{
    ivec2 size = textureSize(pass_dil, 0);
    return texelFetch(pass_dil, clamp(ivec2(p / TILE), ivec2(0), size - 1), 0).r;
}
