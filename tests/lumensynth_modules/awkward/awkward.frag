// A test module: a picture that arithmetic doesn't give back by accident, for tests that compare
// bit for bit. Every pixel has its own colour and coverage from the pixel and the instance's seed:
// a straight colour of 0 .. 2 a channel (so some light is brighter than white) x `gain`, at a
// coverage above 0 up to 1, premultiplied as a Picture wire carries it. Dividing such a colour by
// its alpha and multiplying again, or taking it to sRGB and back, lands a rounding away.
// With `wild` a quarter of the pixels keep their light but have no coverage at all (alpha 0), and
// another quarter carry negative light, as a wire may though no module here means to send it.
// With `infinite` a fifth of the pixels' red is at infinity, as light added up past what a wire
// holds is.
uniform float gain;
uniform int wild;
uniform int infinite;

layout(location = 0) out vec4 picture;

uint scramble(uint x)
{
    x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16;
    return x;
}

float unit(uint h)
{
    return float(h & 0xffffffu) / 16777215.0;
}

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    uint h = scramble(uint(p.x) + 4099u * uint(p.y) + scramble(uint(seed)));
    vec3 colour = 2.0 * gain * vec3(unit(h), unit(scramble(h + 1u)), unit(scramble(h + 2u)));
    float a = (float(scramble(h + 3u) & 0xffffu) + 1.0) / 65536.0;
    picture = vec4(colour * a, a);
    if (wild == 1) {
        int k = (p.x + 2 * p.y) % 4;
        if (k == 0) picture.a = 0.0;
        if (k == 1) picture.rgb = -picture.rgb;
    }
    if (infinite == 1 && (p.x + 3 * p.y) % 5 == 0) picture.r = uintBitsToFloat(0x7f800000u);
}
