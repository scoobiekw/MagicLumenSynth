// Edges (scoobiekw/MagicLumenSynth#259, #292): clean lines along a picture's edges, or along a phase
// or coordinates wire's contours. Its own pass, after the passes Flow DoG, Canny and Paint need
// (tensor.frag, paint.frag, fdog.frag, canny.frag; each runs only while it is used) and the one that
// finds the lines (found.frag); what they share is EdgesCommon.glsl. Its outputs: the picture, the lines alone (`lines`:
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
//   Glow        with glow > 0, the coloured lines (glow_lines.frag) blurred by a Gaussian reaching
//               `glow_radius` px (glow_x.frag, glow_y.frag), times `glow`, eased by 1 - exp(-x) so a
//               strong one fills out and never clips, and screened over the picture output, so the
//               lines keep their colour and Glow comes up from 0 without a jump. The other outputs
//               stay the bare lines
//   Vivid       Input's colours raised toward full brightness, hue kept, so dark parts draw bright lines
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

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec2 gradient;
    float line, response;
    found_line(p, line, gradient, response);
    strength = vec4(vec3(from_wire() ? line : response), 1.0);
    lines = vec4(line);
    vec3 c = line_colour(p, gradient) * line;
    if (behind == 2) picture = input_at(p) * (1.0 - line) + vec4(c, line);
    else if (behind == 3) picture = source_at(p) * (1.0 - line) + vec4(c, line);
    else picture = vec4(c, behind == 1 ? 1.0 : line);
    if (glow > 0.0) {               // its passes ran: the halo over it all, by screen
        vec4 halo = 1.0 - exp(-glow * texture(pass_glow_y, p / (2.0 * glow_size())));
        picture += halo * max(1.0 - picture, 0.0);
    }
    vec4 seed = texelFetch(pass_outline, ivec2(p), 0);     // outline.frag's nearest line (only run while wired)
    float d = distance(seed.xy, p) / max(resolution.x, resolution.y);
    outline = seed.a > 0.0 ? vec4(d, seed.z, 0.0, 1.0) : vec4(0.0);
    distance_to_line = seed.a > 0.0 ? vec4(vec3(d), 1.0) : vec4(0.0);
}
