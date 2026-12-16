// A test module: a white rectangle at alpha a (premultiplied) on transparent black, inside the
// frame, frame-relative (+y down): x from 1/4 to 1/2, y from 1/4 to 3/4, on whole pixels when the
// frame's sides divide by 4. A shape with corners and edges well clear of the frame's.
uniform float a;

layout(location = 0) out vec4 picture;

void main()
{
    vec2 p = vec2(gl_FragCoord.x / resolution.x, 1.0 - gl_FragCoord.y / resolution.y);
    bool inside = p.x > 0.25 && p.x < 0.5 && p.y > 0.25 && p.y < 0.75;
    picture = inside ? vec4(vec3(a), a) : vec4(0.0);
}
