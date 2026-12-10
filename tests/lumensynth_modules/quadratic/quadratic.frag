// A test module: a grey Picture whose level is offset + a x^2 + b y^2 + c x y, x and y in units
// of the canvas's long side from its centre (y down), as an Airy stress function for Polarizer.
uniform float a;
uniform float b;
uniform float c;
uniform float offset;

layout(location = 0) out vec4 picture;

void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 p = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    picture = vec4(vec3(offset + a * p.x * p.x + b * p.y * p.y + c * p.x * p.y), 1.0);
}
