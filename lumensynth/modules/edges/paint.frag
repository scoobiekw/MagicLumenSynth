// Edges' Paint (scoobiekw/MagicLumenSynth#292): the input flattened into painterly patches `paint`
// px in radius, along the edge flow (pass_tensor), by LumenPaint.glsl's anisotropic Kuwahara
// filter, which Watercolour's Painted wash shares.
layout(location = 0) out vec4 painted;

void main()
{
    painted = paint_filter(pass_tensor, gl_FragCoord.xy, paint);
}
