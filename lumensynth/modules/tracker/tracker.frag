// Tracker (docs/modulation-sources.md, section 1; #116, #118, #119): measures the picture wired
// into it on the host's tracker service (services.py), which publishes x, y, area, luminance,
// spread, blobs, flow_x, flow_y and swirl as Measurements. This pass draws its three outputs:
//   picture  what `view` shows: the input as it is, or an overlay to tune against: the keyed area
//            tinted, outside the dish dimmed, the dish's circle and a crosshair at the centroid
//            the service last measured (a frame or two behind the picture)
//   mask     the input's own colour with the keyed area as alpha (premultiplied): a matte for the
//            Mixer, and as a scalar its luminance. `soften` feathers its edge: the key averaged
//            over a disc of that radius (in half the canvas's height); a pixel off the key takes
//            the colour of the keyed pixels it reaches, so the fringe is the dye's colour.
//   around   Coordinates: each pixel's position from the centroid (origin there, y down, the
//            canvas's long side 1, as Pattern's coordinates); as a scalar, the distance from it
//
// The key is the service's (tracking.py), on the picture over black, sRGB-encoded, inside the
// dish: `key` brightness is Rec.709 luminance over track_threshold (the threshold the service
// used: Otsu's with `auto`), or with invert under it; with a clean plate (track_plated), the
// luminance's difference from the plate over it (brighter than the plate; with invert, darker).
// `key` colour is the hue within `tolerance` of `hue` round the HSV circle, for pixels with at
// least MIN_CHROMA of colour (tracking.MIN_CHROMA), and ignores the plate. `key` motion is
// luminance that changed from the frame before (track_previous) by over track_threshold (with
// invert, by under it: what stayed still), and ignores the plate. Positions are -1..+1
// across the canvas's width and height, +x right and +y down (the shared contract); the dish's
// radius is in half the canvas's height.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int view;                   // 0 overlay, 1 input
uniform int key;                    // 0 brightness, 1 colour, 2 motion
uniform int invert;
uniform float hue;
uniform float tolerance;
uniform float soften;
uniform float dish_x;
uniform float dish_y;
uniform float dish_radius;
uniform vec2 track_centre;
uniform float track_area;
uniform float track_threshold;
uniform sampler2D track_plate;      // the clean plate: sRGB-encoded, as the key reads the input
uniform int track_plated;
uniform sampler2D track_previous;   // the frame before (the motion key), sRGB-encoded
uniform int track_has_previous;

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 mask;
layout(location = 2) out vec4 around;

const vec3 KEYED = vec3(1.0, 0.1, 0.6);
const vec3 DISH = vec3(0.1, 0.9, 1.0);
const vec3 CROSS = vec3(1.0, 1.0, 0.2);
const vec3 REC709 = vec3(0.2126, 0.7152, 0.0722);
const float MIN_CHROMA = 0.15;      // tracking.MIN_CHROMA
const int TAPS = 24;                // the feather's taps, on a Vogel spiral

vec4 input_at(ivec2 px)
{
    px = clamp(px, ivec2(0), ivec2(resolution) - 1);
    return plug_picture == 1 ? lumen_picture(texelFetch(in_picture, px, 0), kind_picture) : vec4(0.0);
}

// Whether the pixel at px, whose input is v, is keyed (dish included): the service's key.
bool keyed(ivec2 px, vec4 v)
{
    vec2 p = vec2((float(px.x) + 0.5) / resolution.x * 2.0 - 1.0, 1.0 - (float(px.y) + 0.5) / resolution.y * 2.0);
    if (length(vec2((p.x - dish_x) * resolution.x / resolution.y, p.y - dish_y)) > dish_radius) return false;
    vec3 c = lumen_encode_srgb(v.rgb);
    if (key == 1) {
        float mx = max(c.r, max(c.g, c.b)), chroma = mx - min(c.r, min(c.g, c.b));
        if (chroma < MIN_CHROMA) return false;
        float h = mx == c.r ? mod((c.g - c.b) / chroma, 6.0)
                : mx == c.g ? (c.b - c.r) / chroma + 2.0 : (c.r - c.g) / chroma + 4.0;
        float d = abs(h / 6.0 - fract(hue));
        return min(d, 1.0 - d) <= tolerance;
    }
    float y = dot(c, REC709);
    if (key == 2) {
        if (track_has_previous == 0) return false;
        float was = dot(texelFetch(track_previous, clamp(px, ivec2(0), ivec2(resolution) - 1), 0).rgb, REC709);
        return invert == 1 ? abs(y - was) < track_threshold : abs(y - was) > track_threshold;
    }
    if (track_plated == 1) {
        float was = dot(texelFetch(track_plate, clamp(px, ivec2(0), ivec2(resolution) - 1), 0).rgb, REC709);
        return clamp(invert == 1 ? was - y : y - was, 0.0, 1.0) > track_threshold;
    }
    return invert == 1 ? y < track_threshold : y > track_threshold;
}

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy);
    vec4 v = input_at(here);
    bool lit = keyed(here, v);

    // mask: the key, feathered over a disc of radius soften (half heights) when it is over 0
    float reach = soften * resolution.y * 0.5;
    int taps = reach >= 0.5 ? TAPS : 0;
    float on = lit ? 1.0 : 0.0;
    vec4 dye = lit ? v : vec4(0.0);
    for (int i = 0; i < taps; i++) {
        float r = reach * sqrt((float(i) + 0.5) / float(TAPS));
        float a = float(i) * 2.39996323;                // the golden angle
        ivec2 q = here + ivec2(round(r * vec2(cos(a), sin(a))));
        vec4 w = input_at(q);
        if (keyed(q, w)) {
            on += 1.0;
            dye += w;
        }
    }
    float alpha = on / float(taps + 1);
    vec4 own = lit ? v : (on > 0.0 ? dye / on : vec4(0.0));   // premultiplied
    mask = own * alpha;

    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    around = vec4(cn - track_centre * 0.5 * resolution / ref, 0.0, 1.0);

    if (view == 1) {
        picture = v;
        return;
    }
    vec2 p = vec2(gl_FragCoord.x / resolution.x * 2.0 - 1.0, 1.0 - gl_FragCoord.y / resolution.y * 2.0);
    float aspect = resolution.x / resolution.y;
    float px = 2.0 / resolution.y;                      // one pixel, in half heights
    float d = length(vec2((p.x - dish_x) * aspect, p.y - dish_y));
    vec3 c = v.rgb * (d <= dish_radius ? 1.0 : 0.35);
    if (lit) c = mix(c, KEYED, 0.55);
    if (abs(d - dish_radius) < 1.5 * px) c = DISH;
    if (track_area > 0.0) {
        vec2 q = vec2((p.x - track_centre.x) * aspect, p.y - track_centre.y);
        float arm = 12.0 * px;
        if ((abs(q.x) < px && abs(q.y) < arm) || (abs(q.y) < px && abs(q.x) < arm)) c = CROSS;
    }
    picture = vec4(c, 1.0);
}
