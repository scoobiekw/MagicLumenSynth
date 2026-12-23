// Edges' edge flow (scoobiekw/MagicLumenSynth#292), for Flow DoG and Paint: the structure tensor of
// the input's luma (not the painted picture's: Paint itself is steered by it), smoothed, in three
// runs (pass_index): LumenPaint.glsl's paint_structure(), then paint_smooth() across and down.
layout(location = 0) out vec4 tensor;

void main()
{
    vec2 p = gl_FragCoord.xy;
    if (pass_index == 0) tensor = paint_structure(p);
    else tensor = paint_smooth(pass_tensor, p, pass_index == 1 ? vec2(1.0, 0.0) : vec2(0.0, 1.0));
}
