// Watercolour's Painted wash (Watercolour.glsl): the half-size picture flattened into painterly
// patches a Brush in radius that follow its edges, by shaders/LumenPaint.glsl's anisotropic
// Kuwahara filter (Edges' Paint). It works on sRGB-encoded values, so light over 1 is clipped to 1.
layout(location = 0) out vec4 painted;

void main()
{
    painted = paint_filter(pass_tensor, gl_FragCoord.xy, brush_px());
}
