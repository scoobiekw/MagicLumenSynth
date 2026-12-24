// Color: grades a Picture in one fixed order, on its colour as displayed (sRGB-encoded,
// un-premultiplied), leaving alpha alone:
//   levels -> RGB gain/offset -> HSV -> brightness/contrast/gamma -> tint -> posterize ->
//   threshold -> invert -> channel swap. The host mixes the result over the input (manifest "mix").
// Every parameter's default is the identity, also for values brighter than 1 (wires are float):
// nothing clips them but the stages that must (posterize, threshold). The result is decoded to
// linear light (negatives to 0) and premultiplied again, as every Picture wire carries it. Any kind reads as
// its picture.
//
// With every value neutral (the manifest's "rests", scoobiekw/MagicLumenSynth#887) the picture is the
// input's texel as it came, bit for bit: the host then runs no pass and passes the input on, and
// this pass, where it still draws (at Half size, on another kind, in a loop), must give the same.
// The grade itself gives the input back only to a rounding (sRGB there and back, the alpha divided
// out and multiplied in again).
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float in_black, in_white, levels_gamma, out_black, out_white;
uniform float gain_r, gain_g, gain_b, offset_r, offset_g, offset_b;
uniform float hue_shift, saturation, value;
uniform float brightness, contrast, gamma;
uniform vec3 tint_a, tint_b;            // linear Rec.709 (the host decodes '#rrggbb')
uniform float tint_amount;
uniform float posterize;                // steps; under 2: off
uniform int threshold;
uniform float threshold_level;
uniform int invert;
uniform int channel_swap;               // rgb, rbg, grb, gbr, brg, bgr

layout(location = 0) out vec4 picture;

const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);

vec3 encode(vec3 c)                     // linear -> sRGB
{
    c = max(c, 0.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

vec3 decode(vec3 c)                     // sRGB -> linear
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec3 rgb_to_hsv(vec3 c)
{
    float hi = max(c.r, max(c.g, c.b)), lo = min(c.r, min(c.g, c.b)), d = hi - lo;
    float h = 0.0;
    if (d > 1e-7) {
        if (hi == c.r) h = mod((c.g - c.b) / d, 6.0);
        else if (hi == c.g) h = (c.b - c.r) / d + 2.0;
        else h = (c.r - c.g) / d + 4.0;
    }
    return vec3(h / 6.0, hi > 1e-7 ? d / hi : 0.0, hi);
}

vec3 hsv_to_rgb(vec3 c)
{
    vec3 k = mod(vec3(5.0, 3.0, 1.0) + c.x * 6.0, 6.0);
    return c.z - c.z * c.y * clamp(min(k, 4.0 - k), 0.0, 1.0);
}

vec3 swap(vec3 c, int order)
{
    if (order == 1) return c.rbg;
    if (order == 2) return c.grb;
    if (order == 3) return c.gbr;
    if (order == 4) return c.brg;
    if (order == 5) return c.bgr;
    return c;
}

vec3 grade(vec3 c)
{
    // levels
    c = max((c - in_black) / max(in_white - in_black, 1e-5), 0.0);
    c = pow(c, vec3(1.0 / levels_gamma));
    c = mix(vec3(out_black), vec3(out_white), c);
    // RGB gain and offset
    c = c * vec3(gain_r, gain_g, gain_b) + vec3(offset_r, offset_g, offset_b);
    // HSV
    if (hue_shift != 0.0 || saturation != 1.0 || value != 1.0) {
        vec3 hsv = rgb_to_hsv(max(c, 0.0));
        hsv.x = fract(hsv.x + hue_shift / 360.0);
        hsv.y = clamp(hsv.y * saturation, 0.0, 1.0);
        hsv.z *= value;
        c = hsv_to_rgb(hsv);
    }
    // brightness, contrast, gamma
    c = (c - 0.5) * contrast + 0.5 + brightness;
    c = pow(max(c, 0.0), vec3(1.0 / gamma));
    // tint: colour A for the darks, B for the lights
    float l = clamp(dot(c, LUMA), 0.0, 1.0);
    c = mix(c, mix(encode(tint_a), encode(tint_b), l), tint_amount);
    // posterize
    if (posterize >= 2.0)
        c = min(floor(clamp(c, 0.0, 1.0) * posterize), posterize - 1.0) / (posterize - 1.0);
    // threshold
    if (threshold == 1)
        c = vec3(step(threshold_level, dot(c, LUMA)));
    // invert
    if (invert == 1)
        c = 1.0 - c;
    return swap(c, channel_swap);
}

bool neutral()                          // the manifest's "rests", value for value
{
    return in_black == 0.0 && in_white == 1.0 && levels_gamma == 1.0 && out_black == 0.0 && out_white == 1.0
        && gain_r == 1.0 && gain_g == 1.0 && gain_b == 1.0 && offset_r == 0.0 && offset_g == 0.0 && offset_b == 0.0
        && hue_shift == 0.0 && saturation == 1.0 && value == 1.0
        && brightness == 0.0 && contrast == 1.0 && gamma == 1.0 && tint_amount == 0.0 && posterize == 0.0
        && threshold == 0 && invert == 0 && channel_swap == 0;
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec4 v = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
    if (neutral()) { picture = v; return; }
    float a = v.a;
    vec3 original = a > 0.0 ? encode(v.rgb / a) : vec3(0.0);
    vec3 c = grade(original);
    picture = vec4(decode(max(c, 0.0)) * a, a);
}
