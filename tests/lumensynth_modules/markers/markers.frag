// A test module: a picture with markers at known places, frame-relative (0..1, +y down), on
// opaque dark grey (0.05 linear). Each corner has a square 1/8 of the frame across: red at the
// top-left, green at the top-right, blue at the bottom-right, yellow at the bottom-left. A
// magenta square 1/16 across sits at the centre, and a cyan vertical line 1/32 wide at x = 0.25
// runs from y = 0.25 to 0.75. Colours are full linear light.
layout(location = 0) out vec4 picture;

void main()
{
    vec2 p = vec2(gl_FragCoord.x / resolution.x, 1.0 - gl_FragCoord.y / resolution.y);
    vec3 c = vec3(0.05);
    const float S = 1.0 / 8.0;
    if (p.x < S && p.y < S) c = vec3(1.0, 0.0, 0.0);
    else if (p.x > 1.0 - S && p.y < S) c = vec3(0.0, 1.0, 0.0);
    else if (p.x > 1.0 - S && p.y > 1.0 - S) c = vec3(0.0, 0.0, 1.0);
    else if (p.x < S && p.y > 1.0 - S) c = vec3(1.0, 1.0, 0.0);
    else if (all(lessThan(abs(p - 0.5), vec2(1.0 / 32.0)))) c = vec3(1.0, 0.0, 1.0);
    else if (abs(p.x - 0.25) < 1.0 / 64.0 && abs(p.y - 0.5) < 0.25) c = vec3(0.0, 1.0, 1.0);
    picture = vec4(c, 1.0);
}
