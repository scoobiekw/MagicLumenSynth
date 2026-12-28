// THROWAWAY (#799): the tiles dilated down (dil_x.frag did across).
layout(location = 0) out vec4 o_tile;

void main()
{
    iris_from_params();
    int reach = clamp(int(ceil(coc_max() * irisReach() / TILE)), 1, 48);
    ivec2 p = ivec2(gl_FragCoord.xy);
    int height = textureSize(pass_dil_x, 0).y;
    float m = 0.0;
    for (int i = -reach; i <= reach; ++i)
        m = max(m, texelFetch(pass_dil_x, ivec2(p.x, clamp(p.y + i, 0, height - 1)), 0).r);
    o_tile = vec4(m, 0.0, 0.0, 1.0);
}
