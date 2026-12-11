// A test module: a picture with detail everywhere, for effects to work on. Red runs left to
// right, green bottom to top, blue in 8 px checks, and a white disc sits left of centre, moved
// right by `shift` (a fraction of the width), so a test can make it move between frames.
uniform float shift;

layout(location = 0) out vec4 picture;

void main()
{
    vec2 uv = gl_FragCoord.xy / resolution;
    ivec2 cell = ivec2(gl_FragCoord.xy) / 8;
    vec3 c = vec3(uv.x, uv.y, float((cell.x + cell.y) % 2) * 0.6);
    vec2 d = (gl_FragCoord.xy - vec2((0.35 + shift) * resolution.x, 0.5 * resolution.y)) / resolution.y;
    if (length(d) < 0.2) c = vec3(1.0);
    c = mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
    picture = vec4(c, 1.0);
}
