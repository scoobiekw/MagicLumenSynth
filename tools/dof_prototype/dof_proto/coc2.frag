// THROWAWAY (#799): the signed CoC at half size, canvas px, from the depth at one of each 2x2.
layout(location = 0) out vec4 o_coc;

void main()
{
    o_coc = vec4(coc_of(nearness_at(2 * ivec2(gl_FragCoord.xy))), 0.0, 0.0, 1.0);
}
