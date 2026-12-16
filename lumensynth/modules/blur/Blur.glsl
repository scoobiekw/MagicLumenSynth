// Blur (scoobiekw/MagicLumenSynth#589): a Gaussian blur, cheap enough to leave on a chain. It
// runs on fewer pixels than the canvas has: at half size, or at quarter size once the blur is
// wide enough not to show the difference (Amount over QUARTER_ABOVE and sigma over QUARTER_SIGMA
// full-size px), where a half-size blur would need twice the taps on four times the pixels: at 4K,
// over ten times the cost. Passes:
//   half              the picture shrunk to half size: each texel the mean of the four it covers
//   quarter           (Amount above QUARTER_ABOVE) that shrunk again: one bilinear read, the mean
//                     of four
//   across, blurred   at half size, blurred along x by a Gaussian (separable: 2n taps a pixel, not
//                     n^2), read in pairs, one bilinear read for two taps (linear_gauss); then
//                     along y. At quarter size they draw nothing (one write each, no reads)
//   quarter_across, quarter_blurred   (Amount above QUARTER_ABOVE) the same at quarter size
// A pass's "when" sees only Amount, not sigma in px, so between the two (at 1080p, Amount 0.5 to
// about 0.53; on a canvas under about 1200 px tall, every Amount over 0.5) the quarter-size passes
// run unread: on a 16th of the pixels, a few hundredths of a ms.
//   blur.frag         the result read back at full size (bilinear), and, while the blur is under
//                     SHARP_UNDER px, crossfaded with the picture itself, since halving and
//                     growing back already softens by about a pixel
// Amount 0 rests the module (manifest "rests"): no pass at all, the input passed through, so a
// Blur left in a chain at 0 costs nothing. Lengths are in frame heights, so the blur looks the
// same at any canvas size; its sigma grows as Amount squared (most of the change near the top,
// as Kaleido FX's Fast Blur does), to REACH / 3 at 1.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform float amount;

const float REACH = 0.04;               // at Amount 1, how far the blur reaches (3 sigma), in frame heights
const float SHARP_UNDER = 1.5;          // full-size px of sigma under which the picture itself shows through
const float QUARTER_ABOVE = 0.5;        // the Amount above which the quarter-size passes run (manifest "when")
const float QUARTER_SIGMA = 4.0;        // and the full-size px of sigma above which their blur is used

float sigma_px() { return amount * amount * REACH / 3.0 * resolution.y; }     // full size
bool quartered() { return amount > QUARTER_ABOVE && sigma_px() > QUARTER_SIGMA; }

vec2 half_size() { return ceil(resolution / 2.0); }
vec2 quarter_size() { return ceil(half_size() / 2.0); }

int reach(float sigma) { return int(ceil(3.0 * sigma)); }

float gauss(float x, float sigma) { return exp(-0.5 * x * x / (sigma * sigma)); }

// A target of `size` blurred along `dir` (px) by a Gaussian of sigma (its px) over its taps
// -n .. n, normalised, read in pairs: one bilinear read between taps k and k + 1, placed by their
// weights, sums both, so it reads n + 1 times, not 2n + 1 (Drop shadow's linear_gauss, for all
// four channels). `at` in its px, as gl_FragCoord; the target clamps at its edges.
vec4 linear_gauss(sampler2D t, vec2 size, vec2 at, vec2 dir, float sigma)
{
    sigma = max(sigma, 0.34);
    int n = reach(sigma);
    vec4 sum = texture(t, at / size);
    float total = 1.0;
    for (int k = 1; k <= n; k += 2) {
        float w0 = gauss(float(k), sigma), w1 = k + 1 <= n ? gauss(float(k + 1), sigma) : 0.0;
        float w = w0 + w1;
        vec2 o = (float(k) + w1 / w) * dir;
        sum += w * (texture(t, (at + o) / size) + texture(t, (at - o) / size));
        total += 2.0 * w;
    }
    return sum / total;
}
