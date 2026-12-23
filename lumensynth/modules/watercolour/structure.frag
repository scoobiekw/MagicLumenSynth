// Watercolour's Painted wash, first of its edge flow's three passes (Watercolour.glsl): the
// structure tensor of the half-size picture's luma, by shaders/LumenPaint.glsl.
layout(location = 0) out vec4 structure;

void main()
{
    structure = paint_structure(gl_FragCoord.xy);
}
