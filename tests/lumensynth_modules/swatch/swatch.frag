// A test module: a uniform colour (r, g, b) given in sRGB (0..1) at alpha a, as a Picture wire
// carries it: linear light, premultiplied. With `split`, the left half of the frame is the colour
// and the right half transparent black, with a 1 px white marker at the top-left corner pixel,
// so tests can see where pixels went.
uniform float r;
uniform float g;
uniform float b;
uniform float a;
uniform int split;

layout(location = 0) out vec4 picture;

vec3 to_linear(vec3 c)
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

void main()
{
    picture = vec4(to_linear(vec3(r, g, b)) * a, a);
    if (split == 1) {
        ivec2 p = ivec2(gl_FragCoord.xy);
        if (p.x >= int(resolution.x) / 2) picture = vec4(0.0);
        if (p.x == 0 && p.y == int(resolution.y) - 1) picture = vec4(1.0);
    }
}
