// Twirl: turns the picture about a centre, most at the centre and falling off to nothing at the
// radius, so the picture swirls inside a circle and is untouched outside it (Resolume's Twisted;
// its opacity is this Effect's Mix). Each output pixel reads the source at its own place turned
// back by angle x (1 - r/radius)^2, r its distance from the centre: the square keeps the swirl
// smooth where it meets the untouched picture. As every renderer here (CODING_STANDARDS.md, the
// shared contract) a positive angle turns clockwise and the centre is frame-relative, 0..1 from
// the top-left. The radius is in frame heights and the turning is done in pixels, so the circle
// stays round whatever the frame's aspect. The source is read bilinearly, clamped at its edges.
// The angle moves in time with the tempo through a Modulator (a synced LFO). At angle 0 or radius
// 0 every output pixel reads its own source pixel. Any kind reads as its picture.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float angle, radius, centre_x, centre_y;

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

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec2 res = resolution;
    // (GL's y runs up: the contract's y is flipped into it)
    vec2 centre = vec2(centre_x, 1.0 - centre_y) * res;
    vec2 d = gl_FragCoord.xy - centre;
    float r = radius * res.y;
    float w = r > 0.0 ? max(1.0 - length(d) / r, 0.0) : 0.0;
    if (w == 0.0) { picture = tap(ivec2(gl_FragCoord.xy), ivec2(res)); return; }    // outside: untouched
    float a = radians(angle) * w * w;        // undoing a clockwise turn: counter-clockwise in GL
    float c = cos(a), s = sin(a);
    vec2 p = centre + vec2(c * d.x - s * d.y, s * d.x + c * d.y);
    picture = bilinear(p, ivec2(res));
}
