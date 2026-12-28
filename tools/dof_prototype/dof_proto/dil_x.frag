// THROWAWAY (#799): the tiles dilated across by as far as the largest disc can land from.
layout(location = 0) out vec4 o_tile;

void main()
{
    iris_from_params();
    int reach = clamp(int(ceil(coc_max() * irisReach() / TILE)), 1, 48);
    ivec2 p = ivec2(gl_FragCoord.xy);
    int width = textureSize(pass_tiles, 0).x;
    float m = 0.0;
    for (int i = -reach; i <= reach; ++i)
        m = max(m, texelFetch(pass_tiles, ivec2(clamp(p.x + i, 0, width - 1), p.y), 0).r);
    o_tile = vec4(m, 0.0, 0.0, 1.0);
}
