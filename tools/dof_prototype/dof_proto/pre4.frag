// THROWAWAY (#799): the half prefilter halved again (one bilinear read between its four texels).
layout(location = 0) out vec4 o_colour;

void main()
{
    o_colour = texture(pass_pre2, 2.0 * gl_FragCoord.xy / vec2(textureSize(pass_pre2, 0)));
}
