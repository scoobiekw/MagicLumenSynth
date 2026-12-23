// Watercolour's Painted wash, last of its edge flow's three passes (Watercolour.glsl): the
// structure tensor blurred down too, by shaders/LumenPaint.glsl: which way an edge runs at each pixel.
layout(location = 0) out vec4 tensor;

void main()
{
    tensor = paint_smooth(pass_across, gl_FragCoord.xy, vec2(0.0, 1.0));
}
