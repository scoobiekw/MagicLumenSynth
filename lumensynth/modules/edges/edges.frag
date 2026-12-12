// Edges (scoobiekw/MagicLumenSynth#259): clean lines along a picture's edges, or along a phase or
// coordinates wire's contours, in one pass. Its outputs: the picture, the lines alone (`lines`:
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
// Colour is linear and premultiplied, as wires carry it.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int pair_picture;
uniform int operator;               // 0 sobel, 1 dog
uniform int source;                 // 0 luma, 1 wire
uniform float threshold, softness, width, smoothing, sharpness, spacing;
uniform int colour_mode;            // 0 colour, 1 input, 2 direction
uniform vec3 color;
uniform float rotation;
uniform int behind;                 // 0 transparent, 1 black, 2 input
uniform float steady;
uniform float frame_dt;

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 lines;
layout(location = 2) out vec4 strength;

const float MOST_TAU = 0.1;         // seconds: Steady's time constant at 1
const float DOG_PEAK = 0.1116;      // G(1.6) - G(1) of a unit step at its peak (x = -1.2 sigma e)
const float DIRECTION_L = 0.75, DIRECTION_C = 0.12;     // Direction's OKLCH lightness and chroma

vec4 input_texel(ivec2 i)
{
    if (plug_picture == 0) return vec4(0.0);
    return lumen_picture(texelFetch(in_picture, clamp(i, ivec2(0), ivec2(resolution) - 1), 0), kind_picture);
}

vec4 input_at(vec2 q)               // bilinear, q in px as gl_FragCoord (wires are read texel by texel)
{
    vec2 t = q - 0.5, f = fract(t);
    ivec2 i = ivec2(floor(t));
    return mix(mix(input_texel(i), input_texel(i + ivec2(1, 0)), f.x),
               mix(input_texel(i + ivec2(0, 1)), input_texel(i + ivec2(1, 1)), f.x), f.y);
}

float luma(vec4 v)
{
    return lumen_key_luminance(lumen_encode_srgb(v.rgb));
}

float luma_at(vec2 q)               // blurred by `smoothing`: 5 taps, sigma = smoothing
{
    float l = luma(input_at(q));
    if (smoothing < 0.25) return l;
    float r = smoothing * 1.41421356;
    return 0.5 * l + 0.125 * (luma(input_at(q + vec2(r, r))) + luma(input_at(q + vec2(-r, r)))
                              + luma(input_at(q + vec2(r, -r))) + luma(input_at(q + vec2(-r, -r))));
}

// -- the operators: a response (1: a step of 1 in luma) and the gradient's direction (toward light)

void sobel(vec2 p, out float response, out vec2 gradient)
{
    float h = max(0.5 * width, 0.5);
    float a = luma_at(p + vec2(-h, h)), b = luma_at(p + vec2(0.0, h)), c = luma_at(p + vec2(h, h));
    float d = luma_at(p + vec2(-h, 0.0)), f = luma_at(p + vec2(h, 0.0));
    float g = luma_at(p + vec2(-h, -h)), k = luma_at(p + vec2(0.0, -h)), m = luma_at(p + vec2(h, -h));
    gradient = vec2((c + 2.0 * f + m) - (a + 2.0 * d + g), (a + 2.0 * b + c) - (g + 2.0 * k + m)) * 0.25;
    response = length(gradient);
}

float gauss(vec2 p, float sigma, out vec2 slope)    // luma blurred by G(sigma), 5x5 taps sigma apart
{
    float sum = 0.0, weights = 0.0;
    slope = vec2(0.0);
    for (int y = -2; y <= 2; y++)
        for (int x = -2; x <= 2; x++) {
            vec2 o = vec2(x, y);
            float w = exp(-0.5 * dot(o, o)), l = luma(input_at(p + o * sigma));
            sum += w * l;
            weights += w;
            slope += w * o * l;
        }
    return sum / weights;
}

void dog(vec2 p, out float response, out vec2 gradient)
{
    float sigma_e = max(0.25 * width, 0.35), sigma_r = 1.6 * sigma_e;
    float blur = smoothing * smoothing;
    vec2 unused;
    float e = gauss(p, sqrt(sigma_e * sigma_e + blur), gradient);
    float r = gauss(p, sqrt(sigma_r * sigma_r + blur), unused);
    response = max(r - e, 0.0) / DOG_PEAK * sharpness;
}

float thresholded(float response, float at)        // XDoG's soft threshold, 0 at no response
{
    at = max(at, 1e-4);
    if (response >= at) return 1.0;
    if (softness <= 0.0) return 0.0;
    float zero = 1.0 + tanh(max(-at / softness, -10.0));       // bounded: some drivers' tanh is inf / inf past that
    return clamp((1.0 + tanh(max((response - at) / softness, -10.0)) - zero) / max(1.0 - zero, 1e-6), 0.0, 1.0);
}

// -- contours of a wire -------------------------------------------------------------------------

float wrapped(float d, bool phase)  // a difference of phases across a wrap the short way (coordinates don't wrap)
{
    return phase ? d - floor(d + 0.5) : d;
}

// How much line a field of cycles f has at p, f(i) read at texel i; its gradient out.
float contour(float here, float right, float left, float up, float down, bool phase, out vec2 gradient)
{
    gradient = 0.5 * vec2(wrapped(right - left, phase), wrapped(up - down, phase));
    float dist = abs(here - floor(here + 0.5)) / max(length(gradient), 1e-6);   // px to the nearest whole cycle
    return clamp(0.5 * width + 0.5 - dist, 0.0, 1.0);
}

vec4 wire_texel(ivec2 i)
{
    return texelFetch(in_picture, clamp(i, ivec2(0), ivec2(resolution) - 1), 0);
}

float wire_lines(out vec2 gradient)
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    vec4 c = wire_texel(i), r = wire_texel(i + ivec2(1, 0)), l = wire_texel(i - ivec2(1, 0));
    vec4 u = wire_texel(i + ivec2(0, 1)), d = wire_texel(i - ivec2(0, 1));
    if (c.a <= 0.0) {
        gradient = vec2(0.0);
        return 0.0;
    }
    bool phase = kind_picture == KIND_PHASE;
    vec4 scale = phase ? vec4(1.0) : vec4(1.0 / max(spacing, 1e-4));
    c *= scale; r *= scale; l *= scale; u *= scale; d *= scale;
    vec2 g1, g2;
    float a = contour(c.r, r.r, l.r, u.r, d.r, phase, g1);
    bool second = kind_picture == KIND_COORDINATES || pair_picture == 1;
    float b = second ? contour(c.g, r.g, l.g, u.g, d.g, phase, g2) : 0.0;
    gradient = b > a ? g2 : g1;
    return max(a, b);
}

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
        vec4 v = input_at(p + n * reach);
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
    float line, reach;
    bool wire = source == 1 && plug_picture == 1 && (kind_picture == KIND_PHASE || kind_picture == KIND_COORDINATES);
    float response = 0.0;
    if (wire) {
        line = wire_lines(gradient);
        reach = 1.0;
    } else {
        if (operator == 1) {
            dog(p, response, gradient);
            reach = 3.2 * max(0.25 * width, 0.35) + smoothing;
        } else {
            sobel(p, response, gradient);
            reach = max(0.5 * width, 0.5) + 0.5 + smoothing;
        }
        float at = threshold;
        if (steady > 0.0 && history_strength_count > 0) {
            float last = history_strength(1.0).r, low = threshold * (1.0 - 0.5 * steady);
            response = mix(last, response, 1.0 - exp(-frame_dt / (steady * MOST_TAU)));
            at = mix(threshold, low, clamp((last - low) / max(threshold - low, 1e-6), 0.0, 1.0));
        }
        line = thresholded(response, at);
    }
    strength = vec4(vec3(wire ? line : response), 1.0);
    lines = vec4(line);
    vec3 c = line_colour(p, gradient, reach) * line;
    if (behind == 2) picture = input_at(p) * (1.0 - line) + vec4(c, line);
    else picture = vec4(c, behind == 1 ? 1.0 : line);
}
