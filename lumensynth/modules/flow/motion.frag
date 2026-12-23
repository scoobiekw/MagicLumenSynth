// Flow's motion, at each window texel: the windows' sums solved (FlowCommon.glsl) for the motion
// in small texels a second, +y up, and eased over time by Steady in this target, which a pass
// reads as its last run left it and the host keeps between frames. A run with no change to
// measure keeps what it had.
layout(location = 0) out vec4 motion;

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    vec4 last = texelFetch(pass_motion, i, 0);
    if (!measured()) { motion = last; return; }
    vec3 slopes = texelFetch(pass_tensor_window, i, 0).rgb;
    vec2 changes = texelFetch(pass_change_window, i, 0).rg;
    float xx = slopes.r + NOISE * NOISE, yy = slopes.b + NOISE * NOISE, xy = slopes.g;
    vec2 v = vec2(yy * changes.x - xy * changes.y, xx * changes.y - xy * changes.x) / (xx * yy - xy * xy);
    // Steady's time constant, the same at any frame rate (as an Edges' Steady)
    float toward = steady > 0.0 ? 1.0 - exp(-frame_dt / (steady * MOST_TAU)) : 1.0;
    motion = vec4(mix(last.rg, v, toward), 0.0, 1.0);
}
