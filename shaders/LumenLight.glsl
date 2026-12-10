// MagicLumenSynth's modules that model a Light (Interference, Polarizer): reading the Light's
// spectral table, the fade of detail finer than a pixel, and colours outside the display range.
// One copy, so every such module reads the table the same way (#8).
//
// Set by the host's "light" service (lumensynth/services.py, spectral.py):
uniform sampler2D light_table;  // row 0 Re E, row 1 Im E, as (r, g, b, luminance)
uniform vec3 light_color;       // the Light's white T(0), luminance 1
uniform float light_lambda;     // carrier: nm in one fringe
uniform float light_extent;     // nm the table spans
uniform int light_repeats;      // 1: the table repeats every light_extent; 0: no fringes past it

const float LUMEN_PI = 3.14159265358979;
const vec3 LUMEN_LUMA = vec3(0.2126, 0.7152, 0.0722);     // Rec.709

// The Light at path difference d nm: its interference colour T(d) (rgb) and luminance (a), and
// |gamma(d)|. T is even in d. Texel centres, clamp to edge: no blend with the far end at d = 0.
struct LumenFringe { vec4 colour; float gamma; };

LumenFringe lumen_light_at(float d)
{
    d = abs(d);
    float u = light_repeats == 1 ? fract(d / light_extent) : d / light_extent;
    if (u > 1.0) return LumenFringe(vec4(0.0), 0.0);
    float n = float(textureSize(light_table, 0).x);
    float x = (u * (n - 1.0) + 0.5) / n;
    vec4 re = texture(light_table, vec2(x, 0.25));
    vec4 im = texture(light_table, vec2(x, 0.75));
    float carrier = fract(d / light_lambda);         // cycles
    return LumenFringe(re * lumen_cos_cycles(carrier) - im * lumen_cos_cycles(carrier - 0.25),
                       length(vec2(re.a, im.a)));
}

// sin(pi f) / (pi f), series to x^18 (under 1e-8 at f = 1); 0 past f = 1: detail of f cycles a
// pixel fades to its mean (sinc's negative lobes would be aliases). A series, not the driver's
// sin: some (Apple's software renderer) are only good to ~1e-3, a percent near f = 0.
float lumen_fade(float f)
{
    if (f >= 1.0) return 0.0;
    float x2 = LUMEN_PI * LUMEN_PI * f * f;
    float s = 1.0;
    for (int k = 9; k >= 1; k--) s = 1.0 - s * x2 / float((2 * k) * (2 * k + 1));
    return s;
}

// A colour outside the display range (a negative component) desaturated towards white at the
// same luminance and hue.
vec3 lumen_in_range(vec3 rgb)
{
    float y = max(dot(rgb, LUMEN_LUMA), 0.0);
    float m = min(rgb.r, min(rgb.g, rgb.b));
    if (m < 0.0) rgb = y > 0.0 ? mix(vec3(y), rgb, y / (y - m)) : vec3(0.0);
    return rgb;
}
