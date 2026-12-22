// Edges' Glow, across (EdgesGlow.glsl).
layout(location = 0) out vec4 across;

void main()
{
    across = glow_blur(pass_glow_lines, vec2(1.0, 0.0));
}
