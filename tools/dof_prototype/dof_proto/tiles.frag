// THROWAWAY (#799): the largest |CoC| in each 8x8-px tile, from the half-size CoC (4x4 texels).
layout(location = 0) out vec4 o_tile;

void main()
{
    ivec2 base = 4 * ivec2(gl_FragCoord.xy);
    ivec2 size = textureSize(pass_coc2, 0);
    float m = 0.0;
    for (int j = 0; j < 4; ++j)
        for (int i = 0; i < 4; ++i)
            m = max(m, abs(texelFetch(pass_coc2, min(base + ivec2(i, j), size - 1), 0).r));
    o_tile = vec4(m, 0.0, 0.0, 1.0);
}
