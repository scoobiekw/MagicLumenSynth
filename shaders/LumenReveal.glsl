// Reveal, MagicLumenSynth's own blend mode, the last the Mixer and the Compositor share: a picture
// arrives over another brightest parts first. A pixel comes when x, the crossfade or a layer's
// opacity, passes its brightness, placed between the picture's dark end and bright end so that its
// mean falls in the middle: about half of the picture is there at 0.5, however bright or dark it
// is, and all of the fader does something. A flat picture has no brightest part: it dissolves.
// lumensynth/masks.py's reveal_np is the reference. Include LumenMask.glsl first.
//
// A module measures the arriving picture (reveal_measure), then takes each pixel's share
// (reveal_share). Measure in the vertex stage (a pass's "vertex"), once a corner: measured at every
// pixel, one Reveal layer took 3.5 ms at 1080p where this takes 0.84 (RTX 2070 Super Max-Q).
const int LUMEN_REVEAL = 20;            // blends.SHARED.index("reveal")
const float REVEAL_SOFT = 0.15;         // how much of the fader a pixel's own fade takes
const int REVEAL_GRID = 24;             // the pixels measured, across and down
const float REVEAL_POWER = 16.0;

// How bright a premultiplied pixel looks, 0..1: its Rec.709 light, encoded.
float reveal_brightness(vec4 v)
{
    return pow(clamp(dot(v.rgb, LUMEN_MASK_LUMA), 0.0, 1.0), 1.0 / 2.2);
}

// A picture's dark end, bright end and mean. The ends are power means, which move smoothly as the
// picture does where its darkest and brightest pixels would jump.
vec4 reveal_measure(sampler2D tex, int kind)
{
    vec2 size = vec2(textureSize(tex, 0));
    vec3 sum = vec3(0.0);
    for (int y = 0; y < REVEAL_GRID; y++)
        for (int x = 0; x < REVEAL_GRID; x++) {
            ivec2 at = ivec2((vec2(x, y) + 0.5) / float(REVEAL_GRID) * size);
            float k = reveal_brightness(lumen_picture(texelFetch(tex, at, 0), kind));
            sum += vec3(pow(1.0 - k, REVEAL_POWER), pow(k, REVEAL_POWER), k);
        }
    sum /= float(REVEAL_GRID * REVEAL_GRID);
    return vec4(1.0 - pow(sum.x, 1.0 / REVEAL_POWER), pow(sum.y, 1.0 / REVEAL_POWER), sum.z, 1.0);
}

// How much of the arriving picture shows where it is `v` (premultiplied), measured as `m`, at x.
float reveal_share(vec4 v, vec4 m, float x)
{
    if (x <= 0.0 || x >= 1.0)
        return clamp(x, 0.0, 1.0);
    float span = max(m.y - m.x, 1e-3);
    float mean = clamp((m.z - m.x) / span, 0.1, 0.9);
    float place = pow(clamp((reveal_brightness(v) - m.x) / span, 0.0, 1.0), log(0.5) / log(mean));
    float share = clamp((place - 1.0 + x * (1.0 + REVEAL_SOFT)) / REVEAL_SOFT, 0.0, 1.0);
    return mix(x, share, smoothstep(0.0, 0.1, m.y - m.x));
}
