// Flow's windows: the slopes' and the changes' sums over the part of the frame Smoothing takes as
// moving together, as a Gaussian (sigma half of Smoothing, in frame heights) in two runs
// (pass_index) into a target an eighth of the canvas's size: across from the small target
// `terms` (each read the mean of the 2 x 2 small texels a window texel covers), then down its own
// `window`. Every run reads TAPS places each side, a window texel apart or, for a wider window,
// spread to reach 3 sigma.
const int TAPS = 8;

vec4 window_read(sampler2D terms, sampler2D window, vec2 at)
{
    if (pass_index == 0) return texture(terms, at);
    return texture(window, at);
}

vec4 window_sum(sampler2D terms, sampler2D window)
{
    vec2 size = window_size(), at = gl_FragCoord.xy / size;
    vec2 along = (pass_index == 0 ? vec2(1.0, 0.0) : vec2(0.0, 1.0)) / size;
    float sigma = 0.5 * smoothing * size.y;         // window texels (square, but for the sizes' rounding)
    vec4 sum = window_read(terms, window, at);
    if (sigma < 0.25) return sum;
    float total = 1.0, apart = max(1.0, 3.0 * sigma / float(TAPS));
    for (int k = 1; k <= TAPS; k++) {
        float o = float(k) * apart, w = exp(-0.5 * o * o / (sigma * sigma));
        sum += w * (window_read(terms, window, at + o * along) + window_read(terms, window, at - o * along));
        total += 2.0 * w;
    }
    return sum / total;
}
