// Tracker (docs/modulation-sources.md, section 1; #116): measures the picture wired into it on
// the host's tracker service (services.py), which publishes x, y, area, luminance and spread as
// Measurements. This pass draws what `view` shows: the input as it is, or an overlay to tune
// against: the keyed area tinted, outside the dish dimmed, the dish's circle and a crosshair at
// the centroid the service last measured (a frame or two behind the picture).
//
// The key is on what the service measures: the picture over black, sRGB-encoded, as Rec.709
// luminance, over (or with invert, under) the threshold, inside the dish. Positions are -1..+1
// across the canvas's width and height, +x right and +y down (the shared contract); the dish's
// radius is in half the canvas's height.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int view;                   // 0 overlay, 1 input
uniform float threshold;
uniform int invert;
uniform float dish_x;
uniform float dish_y;
uniform float dish_radius;
uniform vec2 track_centre;
uniform float track_area;

layout(location = 0) out vec4 picture;

const vec3 KEYED = vec3(1.0, 0.1, 0.6);
const vec3 DISH = vec3(0.1, 0.9, 1.0);
const vec3 CROSS = vec3(1.0, 1.0, 0.2);

float encoded_luminance(vec4 v)
{
    return dot(lumen_encode_srgb(v.rgb), vec3(0.2126, 0.7152, 0.0722));
}

void main()
{
    vec4 v = plug_picture == 1
        ? lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture) : vec4(0.0);
    if (view == 1) {
        picture = v;
        return;
    }
    vec2 p = vec2(gl_FragCoord.x / resolution.x * 2.0 - 1.0, 1.0 - gl_FragCoord.y / resolution.y * 2.0);
    float aspect = resolution.x / resolution.y;
    float px = 2.0 / resolution.y;                      // one pixel, in half heights
    float d = length(vec2((p.x - dish_x) * aspect, p.y - dish_y));
    bool in_dish = d <= dish_radius;
    float y = encoded_luminance(v);
    bool active = in_dish && (invert == 1 ? y < threshold : y > threshold);
    vec3 c = v.rgb * (in_dish ? 1.0 : 0.35);
    if (active) c = mix(c, KEYED, 0.55);
    if (abs(d - dish_radius) < 1.5 * px) c = DISH;
    if (track_area > 0.0) {
        vec2 q = vec2((p.x - track_centre.x) * aspect, p.y - track_centre.y);
        float arm = 12.0 * px;
        if ((abs(q.x) < px && abs(q.y) < arm) || (abs(q.y) < px && abs(q.x) < arm)) c = CROSS;
    }
    picture = vec4(c, 1.0);
}
