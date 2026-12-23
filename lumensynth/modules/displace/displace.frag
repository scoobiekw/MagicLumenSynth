// Displace: pushes the picture about by a field. Geometry, Twirl and Kaleidoscope move the whole
// frame by a formula; here each pixel has a push of its own, read from a map: the picture seen
// through moving glass, a heat haze, a lens that follows a subject.
//
// The push at a pixel is how far the picture moves there, in frame heights, +x right and +y down
// (CODING_STANDARDS.md's shared contract): an output pixel shows what its source had one push
// back from it. Push chooses where it comes from:
//   Own slopes    the slope of the picture's own reading as one number (its brightness). Also
//                 what every choice gives while Map is unplugged.
//   Map's slopes  the slope of Map's reading as one number (lumen_scalar): a picture's
//                 brightness, a phase wire's phase in cycles (a Pattern's rings push along
//                 their radii, its lines all one way), a coordinates wire's distance from the
//                 centre.
//   Map as the push   Map's first two values are the push itself: a coordinates wire's x and y,
//                 weighted by its coverage (a Flow's `flow`: the picture is dragged the way it
//                 moves). A picture's red and green read the same way, signed as they are. A
//                 phase or polarization wire has no x and y, so it pushes by its slopes.
// A slope is a central difference a few px apart (SPAN of the frame's height, a whole number of
// px and at least one each way), so a camera's noise doesn't jitter it, in readings per frame
// height. A phase wire's difference is taken the short way round, within half a cycle, so an
// unwrapped phase's seam (a jump of whole cycles, as atan-based patterns have) is no cliff, as
// Interference and Edges read one. The slope tilts a surface whose height is the reading: a
// slope of 1 / STEEP is a tilt of 45 degrees. The push is Amount x the sine of that tilt, down
// the slope, so it follows a gentle slope in proportion and never reaches further than Amount,
// however hard the edge. Down the slope is the way a drop of glass moves what is under it: each
// pixel shows the picture from up the slope, nearer the bright part, so a bright blob magnifies
// what is in it. Turn turns every push clockwise: at 90 degrees a slope's push runs along its
// contours, clockwise round a bright blob, and at 180 it goes up the slope, so the blob shrinks
// what is in it. Amount is field-driven, so a field wired into it pushes only where it is
// bright.
//
// Split scales the push for each colour: red by 1 - Split, green by 1, blue by 1 + Split, so
// edges part into colours as light does in glass. The alpha is then the most of the three
// places' alphas, as RGB shift's is, so the premultiplied colour never exceeds its alpha.
// Relief lights the tilted surface from the top left: the light falling on it scales the
// picture (1 where the map is flat) and a highlight is added where it faces half way between
// the light and the viewer, in the picture's alpha, so a transparent picture stays transparent.
// In Map as the push the surface is still Map's reading as one number.
//
// The source is read bilinearly (wires aren't filtered), each tap through the edge mode. At
// Amount 0 every output pixel reads its own source pixel. No history and no clock, so it holds.
// Any kind reads as its picture. Unplugged, the output is transparent black.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform sampler2D in_map;
uniform int plug_map;
uniform int kind_map;

uniform float amount, turn, split, relief;
uniform int push;                       // own_slopes, map_slopes, map_push
uniform int edge;                       // clamp, mirror, repeat, black

layout(location = 0) out vec4 picture;

const float SPAN = 1.0 / 540.0;         // frame heights each way for a slope: 2 px at 1080p
const float STEEP = 1.0 / 64.0;         // frame heights of height per unit of reading
const vec3 LIGHT = vec3(-0.4851, -0.4851, 0.7276);      // towards Relief's light: up, left and out of the screen
const vec3 HALFWAY = vec3(-0.2610, -0.2610, 0.9294);    // half way from there to the viewer
const float SHINE = 48.0;               // how tight Relief's highlight is

int wrap(int i, int n)                  // i mod n, 0 .. n - 1 also below 0 (GLSL's % isn't defined there)
{
    return clamp(i - n * int(floor(float(i) / float(n))), 0, n - 1);
}

vec4 tap(ivec2 i, ivec2 size)           // one source texel, through the edge mode
{
    if (edge == 0) {
        i = clamp(i, ivec2(0), size - 1);
    } else if (edge == 1) {
        ivec2 m = ivec2(wrap(i.x, 2 * size.x), wrap(i.y, 2 * size.y));
        i = ivec2(m.x >= size.x ? 2 * size.x - 1 - m.x : m.x, m.y >= size.y ? 2 * size.y - 1 - m.y : m.y);
    } else if (edge == 2) {
        i = ivec2(wrap(i.x, size.x), wrap(i.y, size.y));
    } else if (any(lessThan(i, ivec2(0))) || any(greaterThanEqual(i, size))) {
        return vec4(0.0);
    }
    return lumen_picture(texelFetch(in_picture, i, 0), kind_picture);
}

vec4 bilinear(vec2 p, ivec2 size)       // the source at p (GL pixels), between its texels
{
    vec2 t = p - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    return mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
               mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}

float reading(ivec2 i, ivec2 size, bool own)    // the surface's height at a texel: the frame's edge is no cliff
{
    i = clamp(i, ivec2(0), size - 1);
    return own ? lumen_scalar(texelFetch(in_picture, i, 0), kind_picture)
               : lumen_scalar(texelFetch(in_map, i, 0), kind_map);
}

vec2 lean(ivec2 here, ivec2 size, bool own)     // the sine of the surface's tilt, pointing up its slope (y down)
{
    int d = max(1, int(floor(resolution.y * SPAN + 0.5)));
    vec2 rise = vec2(reading(here + ivec2(d, 0), size, own) - reading(here - ivec2(d, 0), size, own),
                     reading(here - ivec2(0, d), size, own) - reading(here + ivec2(0, d), size, own));   // GL's y runs up
    if ((own ? kind_picture : kind_map) == KIND_PHASE) rise -= floor(rise + 0.5);   // across a seam the short way
    vec2 run = rise * resolution.y / float(2 * d) * STEEP;      // the tilt's tangent
    return run / sqrt(1.0 + dot(run, run));
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    ivec2 size = ivec2(resolution);
    ivec2 here = ivec2(gl_FragCoord.xy);
    bool own = push == 0 || plug_map == 0;
    bool given = push == 2 && plug_map == 1 && (kind_map == KIND_COORDINATES || kind_map == KIND_PICTURE);
    float reach = drive_amount(amount);

    vec2 tilt = vec2(0.0);
    if ((reach != 0.0 && !given) || relief > 0.0) tilt = lean(here, size, own);
    vec2 moved = -tilt;                 // down the slope, as glass moves what is under it
    if (given) {
        vec4 m = texelFetch(in_map, here, 0);
        moved = kind_map == KIND_COORDINATES ? m.rg * m.a : m.rg;   // a picture is premultiplied: weighted already
    }
    float a = radians(turn);
    float c = cos(a), s = sin(a);
    moved = reach * vec2(c * moved.x - s * moved.y, s * moved.x + c * moved.y);     // clockwise, y down
    vec2 back = vec2(-moved.x, moved.y) * resolution.y;     // one push back, in GL pixels (y up)

    if (moved == vec2(0.0)) {
        picture = tap(here, size);
    } else if (split > 0.0) {
        vec4 r = bilinear(gl_FragCoord.xy + back * (1.0 - split), size);
        vec4 g = bilinear(gl_FragCoord.xy + back, size);
        vec4 b = bilinear(gl_FragCoord.xy + back * (1.0 + split), size);
        picture = vec4(r.r, g.g, b.b, max(max(r.a, g.a), b.a));
    } else {
        picture = bilinear(gl_FragCoord.xy + back, size);
    }

    if (relief > 0.0) {
        // the surface's unit normal leans down the slope, and out of the screen where it is flat
        vec3 normal = vec3(-tilt, sqrt(max(1.0 - dot(tilt, tilt), 0.0)));
        float lit = max(mix(1.0, dot(normal, LIGHT) / LIGHT.z, relief), 0.0);
        float flat_shine = pow(HALFWAY.z, SHINE);
        float shine = max(pow(max(dot(normal, HALFWAY), 0.0), SHINE) - flat_shine, 0.0) / (1.0 - flat_shine);
        picture = vec4(picture.rgb * lit + picture.a * relief * shine, picture.a);
    }
}
