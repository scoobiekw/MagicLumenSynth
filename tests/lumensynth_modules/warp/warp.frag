// A test module: the canvas's coordinates (origin centre, y down, long side 1), scaled about
// the centre by `scale`, then moved `shift_x` to the right; alpha = `coverage`.
uniform float scale;
uniform float shift_x;
uniform float coverage;

layout(location = 0) out vec4 coordinates;

void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    coordinates = vec4(cn * scale + vec2(shift_x, 0.0), 0.0, coverage);
}
