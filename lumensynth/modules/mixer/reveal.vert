// Mixer, vertex stage: Side B measured once a frame for Reveal (LumenReveal.glsl).
uniform sampler2D in_b;
uniform int plug_b;
uniform int kind_b;
uniform int mode;

flat out vec4 measured_b;

void main()
{
    measured_b = mode == LUMEN_REVEAL && plug_b == 1 ? reveal_measure(in_b, kind_b) : vec4(0.0);
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
