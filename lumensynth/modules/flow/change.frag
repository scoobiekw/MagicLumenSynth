// Flow's changes (FlowCommon.glsl): -slope x the brightness's change a second at each small texel
// that counts, (x, y); nothing on a run with no change to measure.
layout(location = 0) out vec4 change;

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    if (!counted(i) || !measured()) { change = vec4(0.0, 0.0, 0.0, 1.0); return; }
    vec2 g = slope_at(i);
    change = vec4(-g * change_at(i, g), 0.0, 1.0);
}
