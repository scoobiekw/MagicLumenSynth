// Flow's slopes (FlowCommon.glsl): slope slope^T at each small texel that counts, (xx, xy, yy).
layout(location = 0) out vec4 tensor;

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    if (!counted(i)) { tensor = vec4(0.0, 0.0, 0.0, 1.0); return; }
    vec2 g = slope_at(i);
    tensor = vec4(g.x * g.x, g.x * g.y, g.y * g.y, 1.0);
}
