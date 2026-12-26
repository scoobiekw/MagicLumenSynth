// Psychedelic: melts the picture in slow liquid waves, parts its colours at the edges, and turns
// its hues round the colour circle in rainbow contours that follow its shading.
//
// Places are in frame heights from the frame's centre, +x right, +y down (CODING_STANDARDS.md's
// shared contract), so it looks the same at any canvas size. Three things happen, in this order:
//   Melt     each pixel shows the picture from a place pushed up to Melt away. The push is two
//            layers of sine waves bent by each other, Waves of them to a frame height. `flow` is a
//            rate: how many cycles the waves have moved so far. Only whole multiples of it are
//            used, so the waves loop once a cycle. `seed` shifts the waves, so two instances melt
//            differently. Melt is field-driven, so a field wired into it melts only where it is
//            bright. Past the frame's edge the picture is read mirrored.
//   Split    scales the push for each colour, as Displace's does: red by 1 - Split, green by 1,
//            blue by 1 + Split. The alpha is then the most of the three places' alphas, so the
//            premultiplied colour never exceeds its alpha.
//   Color    the hue turns by Bands x brightness + `cycle` turns (`cycle` is a rate too), where
//            brightness is the square root of the linear luminance, 0 black to 1 white. Rainbow
//            crossfades from the picture's own colour to the turned one. Vivid then moves the
//            colour away from its own grey, up to 3 times as far.
// The hue turn and Vivid keep each pixel's sum of red, green and blue (until a colour would go
// below 0, where it is held at 0) and its alpha, so grey stays grey and a transparent picture
// stays as transparent.
//
// The source is read bilinearly (wires aren't filtered). With Melt, Rainbow and Vivid all 0 every
// output pixel is its own source pixel as it came. No history and no clock, so it holds while
// both rates stand still. Any kind reads as its picture. Unplugged, the output is transparent
// black.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float melt, waves, flow, split, rainbow, bands, cycle, vivid;

layout(location = 0) out vec4 picture;

float sin_cycles(float t) { return lumen_cos_cycles(t - 0.25); }

// the input's texel at `at`, as a picture; places past the edge read the edge
vec4 tap(ivec2 at, ivec2 size)
{
    return lumen_picture(texelFetch(in_picture, clamp(at, ivec2(0), size - 1), 0), kind_picture);
}

// the input at `uv` (0 to 1 across and up it), between its texels, mirrored past its edges.
// Wires aren't smoothed, so the four texels round the point are blended here.
vec4 look(vec2 uv)
{
    ivec2 size = textureSize(in_picture, 0);
    uv = 1.0 - abs(1.0 - mod(uv, 2.0));
    vec2 at = uv * vec2(size) - 0.5;
    ivec2 corner = ivec2(floor(at));
    vec2 f = at - floor(at);
    vec4 low = mix(tap(corner, size), tap(corner + ivec2(1, 0), size), f.x);
    vec4 high = mix(tap(corner + ivec2(0, 1), size), tap(corner + ivec2(1, 1), size), f.x);
    return mix(low, high, f.y);
}

// which way, and how far of the Melt (length up to 1), the picture is pushed at the place `p`
vec2 push(vec2 p)
{
    float moved = fract(flow);
    // this instance's own shift, 0 to 1: hashed in whole numbers, as a float holds only 24 of a seed's 31 bits
    float own = float((uint(seed) * 747796405u) >> 8) / 16777216.0;
    vec2 q = p * waves;
    float bend_x = 0.35 * sin_cycles(0.7 * q.x - moved + own);
    float bend_y = 0.35 * sin_cycles(0.8 * q.y + moved - own);
    vec2 wide = vec2(sin_cycles(q.y + moved + bend_x + own),
                     lumen_cos_cycles(0.9 * q.x - moved + bend_y - own));
    vec2 fine = vec2(sin_cycles(2.3 * q.y + 1.1 * q.x - 2.0 * moved + 0.37 + own),
                     sin_cycles(2.1 * q.x - 1.3 * q.y + 2.0 * moved + 0.11 - own));
    return (wide + 0.5 * fine) / 2.2;                       // 2.2 > 1.5 sqrt(2): never longer than 1
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }

    float far = clamp(drive_melt(melt), 0.0, 0.25);      // a wired field can take it out of its range
    bool melts = far > 0.0;
    bool colors = rainbow > 0.0 || vivid > 0.0;

    ivec2 here = ivec2(gl_FragCoord.xy);
    if (textureSize(in_picture, 0) != ivec2(resolution))    // an input of another size than this pass
        here = ivec2(gl_FragCoord.xy / resolution * vec2(textureSize(in_picture, 0)));
    vec4 source = tap(here, textureSize(in_picture, 0));
    if (!melts && !colors) { picture = source; return; }    // nothing to do: the source pixel as it came

    if (melts) {
        // this pixel, from the centre, in frame heights (GL's y runs up: turned over here)
        vec2 p = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - 0.5 * resolution) / resolution.y;
        vec2 away = push(p) * far;                          // frame heights, +y down
        vec2 step_uv = vec2(away.x * resolution.y / resolution.x, -away.y);     // back to GL's y up
        vec2 uv = gl_FragCoord.xy / resolution;
        source = look(uv + step_uv);
        if (split > 0.0) {
            vec4 red = look(uv + step_uv * (1.0 - split));
            vec4 blue = look(uv + step_uv * (1.0 + split));
            source = vec4(red.r, source.g, blue.b, max(source.a, max(red.a, blue.a)));
        }
    }

    vec3 color = source.rgb;                                // premultiplied: all of this is linear in it
    if (colors) {
        const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
        float bright = sqrt(clamp(dot(color, LUMA) / max(source.a, 1e-5), 0.0, 1.0));
        float turn = bands * bright + fract(cycle);
        // turn about the gray axis (Rodrigues' rotation, the axis (1, 1, 1) / sqrt(3))
        float c = lumen_cos_cycles(turn);
        float s = sin_cycles(turn);
        vec3 gray = vec3(dot(color, vec3(1.0 / 3.0)));
        vec3 turned = (color - gray) * c + cross(vec3(0.57735027), color) * s + gray;
        color = mix(color, turned, clamp(rainbow, 0.0, 1.0));
        color = gray + (color - gray) * (1.0 + 2.0 * clamp(vivid, 0.0, 1.0));
        color = max(color, 0.0);
    }

    picture = vec4(color, source.a);
}
