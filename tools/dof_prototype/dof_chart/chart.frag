// THROWAWAY (#799): test pictures with their depth fields, in px of a 1080p canvas, measured from
// its centre, y up. Depth 0 is far, 1 near; the pictures are looked at with the focus at 0.5.
uniform int chart;
layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_depth;

void main()
{
    vec2 p = gl_FragCoord.xy - 0.5 * resolution;
    vec3 c = vec3(0.0);
    float n = 0.5;
    if (chart == 0) {
        // Points 2, 5 and 10 px across (top to bottom), three columns behind the focus (left),
        // three in front of it (right).
        n = p.x < 0.0 ? 0.0 : 1.0;
        vec2 cell = vec2(160.0, 170.0);
        vec2 at = vec2(floor(p.x / cell.x) + 0.5, floor(p.y / cell.y + 0.5)) * cell;
        if (abs(at.x) < 480.0 && abs(at.y) < 200.0) {
            float radius = at.y > 1.0 ? 1.0 : at.y < -1.0 ? 5.0 : 2.5;
            if (length(p - at - vec2(0.5)) <= radius) c = vec3(1.0);
        }
    } else if (chart == 1) {
        // A sharp red disc in front of a checkerboard far behind it, and a green bar near the
        // camera across both.
        bool light = mod(floor(p.x / 24.0) + floor(p.y / 24.0), 2.0) < 1.0;
        c = vec3(light ? 0.9 : 0.02);
        n = 0.0;
        if (length(p - vec2(-60.0, 0.0)) < 150.0) { c = vec3(0.8, 0.05, 0.02); n = 0.5; }
        if (abs(p.x - 170.0 - 0.2 * p.y) < 28.0) { c = vec3(0.03, 0.6, 0.1); n = 1.0; }
    } else {
        // Thin stripes and small squares on a ramp of depth: near at the bottom, far at the top,
        // sharp across the middle.
        c = vec3(mod(p.x, 8.0) < 4.0 ? 0.8 : 0.02);
        if (mod(p.x, 96.0) < 24.0 && mod(p.y, 96.0) < 24.0) c = vec3(1.0, 0.7, 0.1);
        n = clamp(0.5 - p.y / 540.0, 0.0, 1.0);
    }
    o_picture = vec4(c, 1.0);
    o_depth = vec4(vec3(n), 1.0);
}
