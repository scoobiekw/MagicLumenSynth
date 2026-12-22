// What the Edges' passes share (scoobiekw/MagicLumenSynth#259, #292): its uniforms, reading its
// input (bilinear, premultiplied linear), the luma edges are found on (sRGB-encoded, Rec.709), and
// the edge flow: the structure tensor (E, F, G) of that luma, smoothed (tensor.frag), whose
// orientation is the way the edge runs at each pixel.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int pair_picture;
uniform int operator;               // 0 sobel, 1 dog, 2 flow_dog, 3 canny
uniform int source;                 // 0 luma, 1 wire
uniform float threshold, softness, width, smoothing, sharpness, spacing;
uniform int colour_mode;            // 0 colour, 1 input, 2 direction
uniform vec3 color;
uniform float rotation;
uniform int behind;                 // 0 transparent, 1 black, 2 input, 3 painted
uniform float paint;
uniform float steady;
uniform float frame_dt;
uniform float glow, glow_radius, vivid;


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

bool from_wire()                    // the lines are a phase or coordinates wire's contours
{
    return source == 1 && plug_picture == 1 && (kind_picture == KIND_PHASE || kind_picture == KIND_COORDINATES);
}

bool painting()                     // Paint is on: its pass drew pass_paint this frame
{
    return paint > 0.0 && plug_picture == 1;
}

vec4 source_at(vec2 q)              // what the edges are found on: the painted picture, or the input
{
    if (!painting()) return input_at(q);
    return texture(pass_paint, q / resolution);
}

float luma(vec4 v)
{
    return lumen_key_luminance(lumen_encode_srgb(v.rgb));
}

float luma_at(vec2 q)               // blurred by `smoothing`: 5 taps, sigma = smoothing
{
    float l = luma(source_at(q));
    if (smoothing < 0.25) return l;
    float r = smoothing * 1.41421356;
    return 0.5 * l + 0.125 * (luma(source_at(q + vec2(r, r))) + luma(source_at(q + vec2(-r, r)))
                              + luma(source_at(q + vec2(r, -r))) + luma(source_at(q + vec2(-r, -r))));
}

// The edge flow at q (px): the smoothed structure tensor's directions. gradient: across the edge
// (unsigned: the tensor has no sign); tangent: along it; anisotropy 0 (no direction) .. 1 (a clean edge).
void flow_at(vec2 q, out vec2 gradient, out vec2 tangent, out float anisotropy)
{
    vec3 t = texture(pass_tensor, q / resolution).rgb;
    float e = t.x, f = t.y, g = t.z;
    float root = sqrt((e - g) * (e - g) + 4.0 * f * f);
    float angle = 0.5 * atan(2.0 * f, e - g + 1e-12);
    gradient = vec2(cos(angle), sin(angle));
    tangent = vec2(-gradient.y, gradient.x);
    anisotropy = root / max(e + g, 1e-6);
}

float normal_cdf(float x)           // Phi(x), by Abramowitz and Stegun 7.1.26 (error under 1.5e-7)
{
    float z = abs(x) * 0.70710678, t = 1.0 / (1.0 + 0.3275911 * z);
    float erf = 1.0 - t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429)))) * exp(-z * z);
    return 0.5 * (1.0 + sign(x) * erf);
}

vec2 glow_size() { return ceil(resolution / 2.0); }     // the Glow passes' targets: half the canvas, rounded up
