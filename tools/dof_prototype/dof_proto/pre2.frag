// THROWAWAY (#799): the picture at half size, highlights restored.
layout(location = 0) out vec4 o_colour;

void main()
{
    ivec2 i = 2 * ivec2(gl_FragCoord.xy);
    o_colour = 0.25 * (restored(input_at(i)) + restored(input_at(i + ivec2(1, 0)))
                       + restored(input_at(i + ivec2(0, 1))) + restored(input_at(i + ivec2(1, 1))));
}
