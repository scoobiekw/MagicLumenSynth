// Edges (scoobiekw/MagicLumenSynth#259, #292): clean lines along a picture's edges, or along a phase
// or coordinates wire's contours. Its own pass, after the passes Flow DoG, Canny and Paint need
// (tensor.frag, paint.frag, fdog.frag, canny.frag; each runs only while it is used); what they
// share is EdgesCommon.glsl. Its outputs: the picture, the lines alone (`lines`:
// white, alpha the line) and each edge's strength (`strength`: grey, the response after Steady),
// which it keeps as a one-frame history, history_strength (manifest "history"), for Steady.
//
//   luma        the picture over black, sRGB-encoded (so dark and light edges weigh alike), its
//               Rec.709 luminance; blurred first by `smoothing` px
//   Sobel       the gradient by Sobel's 3x3 taps `width` / 2 px apart, as a step in luma (a step
//               of 1 between two flat sides reads 1): lines on both sides of an edge, `width` wide
//   DoG         G(sigma r) - G(sigma e), sigma e = width / 4 and sigma r = 1.6 sigma e (each
//               5x5 taps sigma apart), scaled so a step of 1 peaks at 1, times `sharpness`:
//               positive on the dark side of an edge only, so its lines are thinner
//   Flow DoG    fdog.frag's DoG across the edge flow (tensor.frag), smoothed along it by a line
//               integral over the streamline (sigma FLOW_SIGMA + smoothing px), scaled as DoG's:
//               unbroken, inky lines that follow the shapes, noise averaged away along them
//   Canny       canny.frag's lines one px wide (non-maximum suppression), threshold the strong edge,
//               weak ones down to half of it kept where joined to a strong one (hysteresis); a
//               kept pixel responds at least the threshold, so its line is whole; width doesn't widen it
//   Paint       with paint > 0, paint.frag's anisotropic Kuwahara of the input (pass_paint) is what
//               every operator finds edges on, and what Behind: Painted shows under the lines
//   threshold   a line where the response is over it; under it, softness's tanh ramp (XDoG's,
//               shifted to read 0 at no response)
//   wire        a phase wire's contours: a line where its phase (and a pair's second) is a whole
//               number of cycles, its distance there in px = |phase - round(phase)| / |gradient|
//               (the gradient by central differences of the neighbouring texels, across a wrap
//               taken the short way: a phase's, not a coordinates'), covered `width` px wide and anti-aliased; a coordinates
//               wire's x and y every `spacing`. Exact and noise-free, so Steady leaves them be
//   Steady      the response eases toward what this frame finds with a time constant of
//               steady x MOST_TAU seconds (frame_dt from the frame_step service: the same at any
//               frame rate), so noise averages away before the threshold; and where the eased
//               response was over the threshold last frame, the threshold lowers to
//               threshold x (1 - steady / 2) (hysteresis), so a line doesn't flicker on and off
//               at it. Easing the response, not the line, lets a moving edge's old place fade
//               within a fraction of a second: noise can't hold a line up on its own
//
//   Outline     a coordinates wire (outline.frag, by jump flooding; its passes run only while it is
//               wired): x the distance to the nearest line drawn, in canvas long sides (as a
//               Pattern's coordinates), y that line's direction in turns (0 along x, 0.25 up,
//               0 .. 0.5); with no line anywhere, transparent (no coverage)
//   Distance    the same distance as a grey picture, what a field reads of it (a field reads a
//               coordinates wire as length(x, y), which the direction would swamp)
//
// Colour is linear and premultiplied, as wires carry it.
layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 lines;
layout(location = 2) out vec4 strength;
layout(location = 3) out vec4 outline;
layout(location = 4) out vec4 distance_to_line;

// -- colour -------------------------------------------------------------------------------------

vec3 linear_srgb(vec3 lab)          // OKLab (Björn Ottosson's) to linear sRGB
{
    vec3 lms = mat3(1.0, 1.0, 1.0,
                    0.3963377774, -0.1055613458, -0.0894841775,
                    0.2158037573, -0.0638541728, -1.2914855480) * lab;
    return mat3(4.0767416621, -1.2684380046, -0.0041960863,
                -3.3077115913, 2.6097574011, -0.7034186147,
                0.2309699292, -0.3413193965, 1.7076147010) * (lms * lms * lms);
}

vec3 line_colour(vec2 p, vec2 gradient, float reach)
{
    if (colour_mode == 1) {         // the picture's own colour, a little way to the light side
        vec2 n = length(gradient) > 1e-6 ? normalize(gradient) : vec2(0.0);
        vec4 v = source_at(p + n * reach);
        return v.a > 1e-6 ? v.rgb / v.a : vec3(0.0);
    }
    if (colour_mode == 2) {         // a hue from which way the edge faces, turned by the rotation
        float h = (length(gradient) > 1e-6 ? atan(gradient.y, gradient.x) : 0.0) + radians(rotation);   // atan(0, 0) is undefined
        return clamp(linear_srgb(vec3(DIRECTION_L, DIRECTION_C * cos(h), DIRECTION_C * sin(h))), 0.0, 1.0);
    }
    return color;
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec2 gradient;
    float line, reach, response;
    bool wire;
    edge_line(p, line, gradient, response, reach, wire);
    strength = vec4(vec3(wire ? line : response), 1.0);
    lines = vec4(line);
    vec3 c = line_colour(p, gradient, reach) * line;
    if (behind == 2) picture = input_at(p) * (1.0 - line) + vec4(c, line);
    else if (behind == 3) picture = source_at(p) * (1.0 - line) + vec4(c, line);
    else picture = vec4(c, behind == 1 ? 1.0 : line);
    vec4 seed = texelFetch(pass_outline, ivec2(p), 0);     // outline.frag's nearest line (only run while wired)
    float d = distance(seed.xy, p) / max(resolution.x, resolution.y);
    outline = seed.a > 0.0 ? vec4(d, seed.z, 0.0, 1.0) : vec4(0.0);
    distance_to_line = seed.a > 0.0 ? vec4(vec3(d), 1.0) : vec4(0.0);
}
