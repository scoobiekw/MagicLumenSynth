// Watercolour's Painted wash, second of its edge flow's three passes (Watercolour.glsl): the
// structure tensor blurred across, by shaders/LumenPaint.glsl.
layout(location = 0) out vec4 across;

void main()
{
    across = paint_smooth(pass_structure, gl_FragCoord.xy, vec2(1.0, 0.0));
}
