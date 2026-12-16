// What the Drop shadow's passes share (scoobiekw/MagicLumenSynth#572): its uniforms, the input's
// alpha (the shape the shadow is cast from; outside the frame, its edge carried on, as a shape
// running off the frame most likely does) and the Gaussian both Spread and Blur use. Lengths are
// in frame heights, so a shadow is the same shape at any canvas size.
//
// The shadow is made in up to five passes; each blur is two one-dimensional ones (a Gaussian is
// separable: 2n taps a pixel, not n^2), read in pairs (linear_gauss), so they read targets, which
// the GPU filters, never the input wire, which it doesn't:
//   shape               (spread or blur > 0) the alpha, moved by the offset's whole pixels (so the
//                       shadow is grown and blurred where it lands), and its coverage: 1 wherever
//                       there is any alpha (from 1/255 up)
//   spread_x, spread_y  (spread > 0) both blurred by a Gaussian of sigma spread / 3; the coverage
//                       is cut where it falls to what a straight edge's blur has at 3 sigma, and
//                       takes the blurred alpha's share of it as its alpha: the shape grown by
//                       `spread`, with round corners (as a disc grows it), as opaque as the shape
//                       near it (a shape at 0.3 grows at 0.3). A dot or a line thinner than the
//                       spread blurs fainter, so it grows less (a 1 px line about 4/5)
//   blur_x              (blur > 0) that (or the shape) blurred across, sigma blur / 3
//   drop_shadow.frag    blurred down, moved the rest of the offset (between texels), and the
//                       picture drawn over it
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
    return clamp(texelFetch(in_picture, i, 0).a, 0.0, 1.0);     // every kind's alpha is its a (lumen_picture)
}

vec2 shadow_offset()                    // the shadow's move, in GL px (y up)
{
    float a = radians(angle);
    return distance * resolution.y * vec2(cos(a), -sin(a));     // clockwise on screen: -y in GL
}

ivec2 whole_shift() { return ivec2(floor(shadow_offset())); }

float spread_px() { return spread * resolution.y; }
float blur_px() { return blur * resolution.y; }

// Spread: a Gaussian of sigma spread / 3, out to 4 sigma; the cut is at its tail at 3 sigma
float spread_sigma() { return max(spread_px() / 3.0, 0.34); }
int spread_reach() { return int(ceil(4.0 * spread_sigma())); }
const float SPREAD_CUT = 0.0013499;     // Phi(-3): a straight edge, blurred, 3 sigma outside it
const float SPREAD_SLOPE = 3.283;       // d ln Phi(-x) / dx there (phi(3) / Phi(-3)), per sigma

// Blur: a Gaussian of sigma blur / 3, out to 3 sigma (blur)
float blur_sigma() { return max(blur_px() / 3.0, 0.34); }
int blur_reach() { return int(ceil(3.0 * blur_sigma())); }

float gauss(float x, float sigma) { return exp(-0.5 * x * x / (sigma * sigma)); }

// A target's red and green blurred along `dir` (px) by a Gaussian of sigma over its taps -n .. n,
// normalised, read in pairs: one bilinear read between taps k and k + 1, placed by their weights,
// sums both (linear sampling), so it reads n + 1 times, not 2n + 1. `at` in px, as gl_FragCoord.
// Targets clamp at their edges, as input_alpha does.
vec2 linear_gauss(sampler2D t, vec2 at, vec2 dir, float sigma, int n)
{
    vec2 sum = texture(t, at / resolution).rg;
    float total = 1.0;
    for (int k = 1; k <= n; k += 2) {
        float w0 = gauss(float(k), sigma), w1 = k + 1 <= n ? gauss(float(k + 1), sigma) : 0.0;
        float w = w0 + w1;
        vec2 o = (float(k) + w1 / w) * dir;
        sum += w * (texture(t, (at + o) / resolution).rg + texture(t, (at - o) / resolution).rg);
        total += 2.0 * w;
    }
    return sum / total;
}
