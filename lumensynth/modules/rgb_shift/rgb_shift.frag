// RGB shift: moves each colour channel of the picture by its own distance in its own direction,
// so the channels part into coloured fringes (Resolume's RGB Rotate; a spatial shift, where
// Delay's RGB mode is one in time). Each channel's direction is an angle, 0 to the right and, as
// every renderer here (CODING_STANDARDS.md, the shared contract), positive turning clockwise (90:
// down); rotate turns all three together. Distances are in frame heights, so a shift is the same
// length whichever way it points. Each channel is read bilinearly from its own place, clamped at
// the source's edges; the alpha is the most of the three places' alphas, so a channel moved off
// an opaque picture's edge stays opaque and the premultiplied colour never exceeds its alpha. At
// distance 0 for all three every output pixel reads its own source pixel. Any kind reads as its
// picture.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float distance_r, direction_r, distance_g, direction_g, distance_b, direction_b, rotate;

layout(location = 0) out vec4 picture;

vec4 tap(ivec2 i, ivec2 size)           // one source texel, clamped at the edges
{
    return lumen_picture(texelFetch(in_picture, clamp(i, ivec2(0), size - 1), 0), kind_picture);
}

vec4 bilinear(vec2 p, ivec2 size)       // the source at p (pixels), between its texels
{
    vec2 t = p - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    return mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
               mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}

vec2 shift(float distance, float direction)     // a channel's move, in GL pixels (y up)
{
    float a = radians(direction + rotate);
    return distance * resolution.y * vec2(cos(a), -sin(a));     // clockwise on screen: -y in GL
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    ivec2 size = ivec2(resolution);
    vec2 here = gl_FragCoord.xy;
    // a channel moved by v shows here what its source had at here - v
    vec4 r = bilinear(here - shift(distance_r, direction_r), size);
    vec4 g = bilinear(here - shift(distance_g, direction_g), size);
    vec4 b = bilinear(here - shift(distance_b, direction_b), size);
    picture = vec4(r.r, g.g, b.b, max(max(r.a, g.a), b.a));
}
