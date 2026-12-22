// Edges' Glow, down (EdgesGlow.glsl): the glow edges.frag adds.
layout(location = 0) out vec4 blurred;

void main()
{
    blurred = glow_blur(pass_glow_x, vec2(0.0, 1.0));
}
