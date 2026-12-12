// A test module: with `poison`, NaN in the left half of the frame and +Inf in the right, as a
// broken upstream module might send; without it, opaque black.
uniform int poison;

layout(location = 0) out vec4 picture;

void main()
{
    float one = float(poison), inf = one / (1.0 - one);
    picture = poison == 1 ? (gl_FragCoord.x < resolution.x / 2.0 ? vec4(inf - inf) : vec4(inf)) : vec4(0.0, 0.0, 0.0, 1.0);
}
