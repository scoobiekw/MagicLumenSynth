// A test module: grey noise that depends only on the pixel and the instance's seed.
layout(location = 0) out vec4 picture;

uint scramble(uint x)
{
    x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16;
    return x;
}

void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    uint h = scramble(uint(p.x) + 4099u * uint(p.y) + scramble(uint(seed)));
    picture = vec4(vec3(float(h & 0xffffu) / 65535.0), 1.0);
}
