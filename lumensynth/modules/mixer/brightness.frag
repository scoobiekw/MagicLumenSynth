// Mixer, before Reveal: Side B measured (LumenReveal.glsl) into the target's first pixel.
uniform sampler2D in_b;
uniform int plug_b;
uniform int kind_b;

layout(location = 0) out vec4 brightness;

void main()
{
    bool first = plug_b == 1 && all(lessThan(gl_FragCoord.xy, vec2(1.0)));
    brightness = first ? reveal_measure(in_b, kind_b, REVEAL_FINE) : vec4(0.0);
}
