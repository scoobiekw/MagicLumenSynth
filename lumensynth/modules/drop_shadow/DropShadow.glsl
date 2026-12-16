// What the Drop shadow's passes share (scoobiekw/MagicLumenSynth#572): its uniforms, the input's
// alpha (the shape the shadow is cast from; outside the frame, its edge carried on, as a shape
// running off the frame most likely does) and the Gaussian both
// Spread and Blur use. Lengths are in frame heights, so a shadow is the same shape at any canvas
// size.
//
// The shadow's alpha is made in up to four passes, each one-dimensional (a Gaussian is separable,
// so two 1D passes cost 2r taps a pixel where one 2D pass would cost r^2):
//   spread_x, spread_y  (spread > 0) the alpha blurred by a Gaussian of sigma spread / 3, then cut
//                       where it falls to what a straight edge's blur has at 3 sigma, as a share
//                       of the most alpha near it: the shape grown by `spread`, with round corners
//                       (as a disc would grow it), as opaque as it was. A dot or a line thinner
//                       than the spread blurs fainter, so it grows less (a 1 px line about 4/5)
//   blur_x              (blur > 0) that shape (or the alpha) blurred across, sigma blur / 3
//   drop_shadow.frag    blurred down and the picture drawn over it
// The passes that read the picture read it moved by the offset's whole pixels (shifted_alpha), so
// the shadow is grown and blurred where it lands: what grows or blurs past the frame's edge is
// what falls outside it anyway. The last pass moves it the rest of the way, between texels.
// Each pass is skipped while its parameter is 0 (its "when"), and the passes after it read
// around it by the same test.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform vec3 color;
uniform float opacity, distance, angle, blur, spread;
uniform int shadow_only;

float input_alpha(ivec2 i)              // the picture's alpha at a texel; outside, the nearest edge's
{
    if (plug_picture == 0) return 0.0;
    i = clamp(i, ivec2(0), ivec2(resolution) - 1);
    return clamp(lumen_picture(texelFetch(in_picture, i, 0), kind_picture).a, 0.0, 1.0);
}

vec2 shadow_offset()                    // the shadow's move, in GL px (y up)
{
    float a = radians(angle);
    return distance * resolution.y * vec2(cos(a), -sin(a));     // clockwise on screen: -y in GL
}

ivec2 whole_shift() { return ivec2(floor(shadow_offset())); }

float shifted_alpha(ivec2 i)            // the picture's alpha moved by the offset's whole pixels
{
    return input_alpha(i - whole_shift());
}

vec4 target_at(sampler2D t, ivec2 i)    // a target at a texel; outside, the nearest edge's
{
    return texelFetch(t, clamp(i, ivec2(0), ivec2(resolution) - 1), 0);
}

float spread_px() { return spread * resolution.y; }
float blur_px() { return blur * resolution.y; }

// Spread: a Gaussian of sigma spread / 3, out to 4 sigma; the cut is at its tail at 3 sigma
float spread_sigma() { return max(spread_px() / 3.0, 0.34); }
int spread_reach() { return int(ceil(4.0 * spread_sigma())); }
const float SPREAD_CUT = 0.0013499;     // Phi(-3): a straight edge, blurred, 3 sigma outside it
const float SPREAD_SLOPE = 3.283;       // d ln Phi(-x) / dx there (phi(3) / Phi(-3)), per sigma

// Blur: a Gaussian of sigma blur / 3, out to 3 sigma (blur), normalised over the taps it takes
float blur_sigma() { return max(blur_px() / 3.0, 0.34); }
int blur_reach() { return int(ceil(3.0 * blur_sigma())); }

float gauss(float x, float sigma) { return exp(-0.5 * x * x / (sigma * sigma)); }
