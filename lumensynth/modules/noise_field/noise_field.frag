// Noise field (#879): Thin film's flow noise let out (shaders/LumenNoise.glsl), as a picture and,
// which is the point, as coordinates: wired into a Pattern's Coordinates it bends the pattern, and
// its Push into a Displace's Map bends a camera. A generator: no inputs, no history, no clock of
// its own, so it holds while Drift is 0.
//
// Places are in frame heights from the frame's centre, +x right, +y down (CODING_STANDARDS.md's
// shared contract), so it looks the same at any canvas size. At each pixel p, in the noise's own
// units q = p / Scale:
//   1. The swirl (Swirl above 0): q is carried back along the noise's curl, Thin film's midpoint
//      step of Swirl x 0.35. Swirl is field-driven.
//   2. The warp: the noise fed into itself (domain warping, after Quilez:
//      https://iquilezles.org/articles/warp/). a = (n(q), n(q + c1)) and b = (n(q + FEED a + c2),
//      n(q + FEED a + c3)), n the noise of `Detail` octaves. The place the noise is read is
//      s = q + FEED Warp a up to Warp 1, then s = q + FEED (a turning into b) up to Warp 2.
//   3. Height h = n(s) and a second one, g = n(s + c4).
// Loop: each lattice gradient turns a whole number of turns as Drift's position goes once round
// (1 = one loop), so at whole loops a bar the noise comes back to itself on the bar.
// Outputs:
//   picture      v = 0.5 + CONTRAST h, clamped to 0..1, as the grey a screen shows as v (linear
//                light on the wire, as every picture), so a Color map walks its ramp evenly
//                through the noise; alpha 1.
//   phase        4 v cycles, not clamped, so four cycles from black to white: amplitude 1,
//                coverage 1.
//   coordinates  where the noise moves this pixel to, in the units Pattern's Coordinates has
//                (from the centre, y down, the long side 1): the plain place + Amount (field-driven)
//                x (h, g) x REACH, so at Amount 0 it is the plain frame.
//   push         the same move turned round, in frame heights: what Displace's Map as the push
//                takes, so at its Amount 1 it reads a picture at those coordinates.
// An output nothing reads is not drawn (the host drops it), so g is only worked out for the
// coordinates and the push.
uniform float scale, detail, warp, swirl, drift, amount;

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 phase;
layout(location = 2) out vec4 coordinates;
layout(location = 3) out vec4 push;

const float FEED = 1.5;             // how many lattice cells the noise moves where it is read by, fed in
const float CONTRAST = 0.85;        // how far the height spreads round mid-grey
const float REACH = 2.0;            // a move of Amount 1 is about a frame height at its largest
const float CYCLES = 4.0;           // the phase's cycles from black to white

// Linear light that a screen, and a Color map, sees as the grey `c` (sRGB's decoding).
float shown(float c)
{
    return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
}

// The noise's height at q: Detail octaves, each half the size and height of the one before, the
// last faded in by Detail's fraction, each read from a place of its own.
float n(vec2 q, float loop)
{
    float sum = 0.0, amp = 1.0, freq = 1.0;
    for (int o = 0; float(o) < detail; o++) {
        sum += amp * clamp(detail - float(o), 0.0, 1.0)
             * noise_d(q * freq + vec2(17.3, 5.9) * float(o), o, loop).x;
        amp *= 0.5;
        freq *= 2.0;
    }
    return sum;
}

void main()
{
    vec2 res = resolution;
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y) - 0.5 * res;   // from the centre, y down
    float loop = fract(drift);
    vec2 q = px / res.y / max(scale, 1e-3);

    float stir = max(drive_swirl(swirl), 0.0);
    if (stir > 0.0) {
        float stride = 0.35 * stir;
        q -= stride * curl(midstep(q, loop, stride));
    }

    vec2 s = q;
    float w = clamp(warp, 0.0, 2.0);
    if (w > 0.0) {
        vec2 a = vec2(n(q, loop), n(q + vec2(5.2, 1.3), loop));
        if (w > 1.0) {
            vec2 fed = q + FEED * a;
            vec2 b = vec2(n(fed + vec2(1.7, 9.2), loop), n(fed + vec2(8.3, 2.8), loop));
            s = q + FEED * mix(a, b, w - 1.0);
        } else {
            s = q + FEED * w * a;
        }
    }

    float h = n(s, loop);
    float v = 0.5 + CONTRAST * h;
    picture = vec4(vec3(shown(clamp(v, 0.0, 1.0))), 1.0);
    phase = vec4(CYCLES * v, 0.0, 1.0, 1.0);

    float ref = max(res.x, res.y);
    vec2 move = drive_amount(amount) * REACH * vec2(h, n(s + vec2(31.4, 47.2), loop));    // frame heights
    coordinates = vec4(px / ref + move * res.y / ref, 0.0, 1.0);
    push = vec4(-move, 0.0, 1.0);
}
