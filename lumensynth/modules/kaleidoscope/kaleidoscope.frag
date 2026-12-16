// Kaleidoscope: folds the picture through mirrors. Each output pixel is mapped back into the
// source (an inverse mapping) through two transforms with the fold between them:
//   the pattern's: about its centre, its turn (rotate + spin) and zoom undone, which places the
//     mirrors: they meet at the centre and turn and zoom about it;
//   the fold: into one cell of the mirrors (Shape): a wedge of Segments about the centre
//     (radial), an equilateral triangle with a corner at the centre (triangles: three mirrors,
//     the plane filled with its reflections) or a square with a corner at the centre (square:
//     four mirrors);
//   the source's: what that cell sees, turned (source_rotate + source_spin) and zoomed about the
//     source's own centre, which Source X/Y moves, so the picture flows under mirrors that stay;
//     then stretched along the source's own axes (source_zoom_x and _y, Kaleido FX's Tex Width
//     and Height, #589).
// Two more of Kaleido FX's, before and after the fold: Ratio stretches the mirrored space on the
// frame's axes before anything else, to stripes at either end; Polar reads the folded point by
// its angle and distance in place of across and up, so the picture streaks along the spokes.
// Then the edge mode for what falls outside the source. At the defaults it is Geometry's old
// kaleidoscope (mirror: kaleidoscope): six wedges, the first from straight up turning left.
// As every renderer here (CODING_STANDARDS.md, the shared contract): +x moves right, +y moves
// down and a positive angle turns clockwise; the centre is frame-relative, 0..1 from the
// top-left, and spins are the host's accumulated turns (a rate per bar of the master clock).
// Rotates are against the canvas (manifest "absorbs"). Weight is the host's motion: the shader
// never sees it. Everything is done in pixels, so the mirrors keep their angles whatever the
// frame's aspect.
//
// Cheap on the GPU, since a show runs several: one pass, one bilinear read through the hardware
// (the host's kaleidoscope service binds a linear sampler with the edge mode's wrap to the
// input), and everything that is the same for every pixel worked out once a frame on the CPU by
// that service: the centre in pixels, the cos and sin of both turns over their zooms, the
// wedges, the cell's size and the seam's width (services.py). Triangles and squares fold by
// reflecting across their mirrors' normals, a few dot products and no atan. The read takes no
// derivatives (textureLod, level 0): across a fold line the coordinate's derivative jumps, and
// a lookup that derived its footprint from it would show a line of wrong texels there; the
// wires have no mip levels, so level 0 is what any footprint would pick. Any kind reads as its
// picture: a picture is filtered by the hardware; another kind (a phase, whose texels can be a
// whole cycle apart) is read as its four nearest texels, each as its picture, blended, as
// Geometry reads every kind (still through the sampler, so the edge mode wraps each).
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

// once a frame, from the kaleidoscope service (services.py)
uniform vec2 kaleido_centre;            // the pattern's centre, GL px (y up)
uniform vec2 kaleido_pattern;           // (cos, sin) of the pattern's turn, over its zoom
uniform vec2 kaleido_look;              // (cos, sin) of the source's turn, over its zoom
uniform vec2 kaleido_source_centre;     // where the pattern's centre reads in the source, GL px
uniform vec2 kaleido_source_stretch;    // 1 / source_zoom_x, 1 / source_zoom_y: along the source's own axes
uniform int kaleido_shape;              // 0 radial, 1 triangles, 2 square
uniform vec2 kaleido_wedges;            // radial: each count's wedge, radians (2 pi / n)
uniform float kaleido_blend;            // radial: how far to the second count (0: only the first)
uniform float kaleido_cell;             // triangles, square: the cell's side, px (zoomed: pattern px)
uniform vec2 kaleido_seam;              // the seam's width squared: radians^2 for each count (radial), or px^2
uniform int kaleido_reflect;            // 1: the edge mode is reflect (folded here; the sampler clamps)
uniform vec2 kaleido_spike;             // radial: Spike X (stars) and Y (polygons), 0 .. 1 (0, 0: round)
uniform vec2 kaleido_ratio;             // the mirrored space's scale across and up (Ratio): (1, 1) at 0.5
uniform int kaleido_polar;              // 1: the folded point read by angle and distance (Polar)
uniform vec2 kaleido_polar_scale;       // polar: the source's px per radian across, and per px of distance up

layout(location = 0) out vec4 picture;

const float SQRT3 = 1.73205080757;
const float QUARTER = 1.57079632679;    // a quarter turn, radians
const vec2 N60 = vec2(0.86602540378, -0.5);      // the triangle's mirror at 60°, normal into its cell
const vec2 N120 = vec2(0.86602540378, 0.5);      // the mirror at 120°, normal towards 60°

float push(float d, float seam)         // how far a seam moves a point d from a mirror line, inwards
{
    return sqrt(d * d + seam) - d;
}

float push(float d)
{
    return push(d, kaleido_seam.x);
}

// Spike (Kaleido FX's Spike X and Y): how far out a point a radians from the wedge's first
// mirror reads, as a share of its distance from the centre, so the rings round the centre bend
// into straight-sided shapes, their corners on the wedge's other mirror (a = wedge / 2). Y reads
// at the distance along the first mirror's line (r cos a): a ring becomes a polygon, a side to
// each wedge (Segments sides). X reads along a line tilted back by SPIKE_TILT of what is left of a
// quarter turn past the far mirror (r cos(a + k) / cos k): a ring becomes a star, its points
// sharper the more it tilts. Each crossfades from 1 (round) by its amount; both multiply.
const float SPIKE_TILT = 0.85;

float spike(float a, float wedge)
{
    float k = SPIKE_TILT * (QUARTER - 0.5 * wedge);
    return mix(1.0, cos(a + k) / cos(k), kaleido_spike.x) * mix(1.0, cos(a), kaleido_spike.y);
}

vec2 radial(vec2 d, float wedge, float seam)    // into the wedge from straight up, turning left (GL: anticlockwise)
{
    if (d == vec2(0.0)) return d;                   // the centre itself (atan(0, 0) is undefined)
    float a = mod(atan(d.y, d.x) - QUARTER, wedge);
    a = min(a, wedge - a);                          // 0 .. wedge / 2: each wedge mirrored into the first
    if (seam > 0.0) a += push(a, seam) - push(0.5 * wedge - a, seam);
    float r = length(d);
    if (kaleido_spike != vec2(0.0)) r *= spike(a, wedge);   // the same for every pixel: no cost at 0
    return r * vec2(-sin(a), cos(a));               // straight up turned left by a
}

vec2 triangles(vec2 v)                  // into the triangle between the mirrors at 0° and 60° from the centre
{
    float side = kaleido_cell;          // the triangles' corners where six meet, like the centre, lie on a
    vec2 q = vec2(2.0 / 3.0 * v.x, (SQRT3 * v.y - v.x) / 3.0) / side;    // hexagonal lattice: the nearest
    vec3 c = vec3(q, -q.x - q.y);                                       // one (cube rounding)
    vec3 r = floor(c + 0.5);
    vec3 off = abs(r - c);
    if (off.x > off.y && off.x > off.z) r.x = -r.y - r.z;
    else if (off.y > off.z) r.y = -r.x - r.z;
    v -= side * vec2(1.5 * r.x, SQRT3 * (r.y + 0.5 * r.x));            // about it, the six round it
    v.y = abs(v.y);                                                     // folded into one by its three
    v -= 2.0 * min(dot(v, N120), 0.0) * N120;                           // mirrors
    v -= 2.0 * min(dot(v, N60), 0.0) * N60;
    if (kaleido_seam.x > 0.0) {
        v += vec2(0.0, push(v.y));
        v += push(dot(v, N60)) * N60;
        v -= push(0.5 * SQRT3 * side - dot(v, N120)) * N120;            // the far side
    }
    return v;
}

vec2 square(vec2 v)                     // into the square between the mirrors through the centre
{
    float side = kaleido_cell;
    v = abs(mod(v + side, 2.0 * side) - side);      // 0 .. side on each axis
    if (kaleido_seam.x > 0.0) v += vec2(push(v.x), push(v.y)) - vec2(push(side - v.x), push(side - v.y));
    return v;
}

// Polar (Kaleido FX's Polar): the folded point read by its angle and distance from the centre in
// place of across and up: its angle from straight up runs across the source, a frame height to
// the radian, and its distance up it at half its own, so the picture streaks out along the
// spokes, finest at the centre, and opens into its shapes further out.
vec2 polar(vec2 f)
{
    if (f == vec2(0.0)) return f;                   // the centre itself (atan(0, 0) is undefined)
    return kaleido_polar_scale * vec2(atan(-f.x, f.y), length(f));
}

vec4 look(vec2 f)                       // the source as a folded point f (pattern px from the centre) sees it
{
    if (kaleido_polar == 1) f = polar(f);
    vec2 s = kaleido_source_centre + kaleido_source_stretch * vec2(kaleido_look.x * f.x - kaleido_look.y * f.y,
                                                                   kaleido_look.y * f.x + kaleido_look.x * f.y);
    vec2 uv = s / resolution;
    if (kaleido_reflect == 1) uv = 1.0 - abs(1.0 - mod(uv, 2.0));
    if (kind_picture == KIND_PICTURE) return textureLod(in_picture, uv, 0.0);
    vec2 t = uv * resolution - 0.5;                 // another kind: its four texels, each as its picture
    vec2 w = fract(t);                              // the second texel's weight on each axis
    vec2 c = (floor(t) + 0.5) / resolution;         // a texel's centre: the linear sampler reads it alone
    vec2 px = 1.0 / resolution;
    return mix(mix(lumen_picture(textureLod(in_picture, c, 0.0), kind_picture),
                   lumen_picture(textureLod(in_picture, c + vec2(px.x, 0.0), 0.0), kind_picture), w.x),
               mix(lumen_picture(textureLod(in_picture, c + vec2(0.0, px.y), 0.0), kind_picture),
                   lumen_picture(textureLod(in_picture, c + px, 0.0), kind_picture), w.x), w.y);
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec2 d = kaleido_ratio * (gl_FragCoord.xy - kaleido_centre);    // stretched (Ratio), on the frame's axes,
                                                    // then the pattern's turn and zoom undone (undoing a
    d = vec2(kaleido_pattern.x * d.x - kaleido_pattern.y * d.y,     // clockwise turn: anticlockwise in GL)
             kaleido_pattern.y * d.x + kaleido_pattern.x * d.y);
    if (kaleido_shape == 1) picture = look(triangles(d));
    else if (kaleido_shape == 2) picture = look(square(d));
    else {
        picture = look(radial(d, kaleido_wedges.x, kaleido_seam.x));
        if (kaleido_blend > 0.0)
            picture = mix(picture, look(radial(d, kaleido_wedges.y, kaleido_seam.y)), kaleido_blend);
    }
}
