// THROWAWAY (#799): the quarter prefilter halved again.
layout(location = 0) out vec4 o_colour;

void main()
{
    o_colour = texture(pass_pre4, 2.0 * gl_FragCoord.xy / vec2(textureSize(pass_pre4, 0)));
}
