// Flow noise (Perlin and Neyret 2001): gradient noise whose lattice gradients turn, so it churns
// in place and, after one turn of `loop`, is back exactly as it began. Shared by Thin film (#763)
// and Noise field (#879), which include it. `loop` is how far round that turn, 0 to 1. Places are
// in lattice cells. The gradients come from the instance's seed, so two instances differ.
const float TAU = 6.28318530718;

// pcg3d (Jarzynski and Olano 2020): two random numbers in [0, 1) for a lattice point, an octave
// and the instance's seed.
vec2 lattice_random(ivec2 cell, int octave)
{
    uvec3 v = uvec3(uvec2(cell + 65536), uint(octave) * 747796405u + uint(seed));
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return vec2(v.xy >> 8u) / 16777216.0;
}

// A lattice point's gradient: a random direction turning `turns` whole turns a loop, either way.
vec2 gradient(ivec2 cell, int octave, float loop)
{
    vec2 r = lattice_random(cell, octave);
    float turns = float(octave + 1) * (r.y < 0.5 ? -1.0 : 1.0);
    float a = TAU * fract(r.x + turns * loop);
    return vec2(cos(a), sin(a));
}

// Gradient noise and its derivative (value, d/dx, d/dy), quintic fade (Quilez's form).
vec3 noise_d(vec2 q, int octave, float loop)
{
    ivec2 i = ivec2(floor(q));
    vec2 f = q - floor(q);
    vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
    vec2 ga = gradient(i, octave, loop), gb = gradient(i + ivec2(1, 0), octave, loop);
    vec2 gc = gradient(i + ivec2(0, 1), octave, loop), gd = gradient(i + ivec2(1, 1), octave, loop);
    float va = dot(ga, f), vb = dot(gb, f - vec2(1.0, 0.0));
    float vc = dot(gc, f - vec2(0.0, 1.0)), vd = dot(gd, f - vec2(1.0, 1.0));
    float k = va - vb - vc + vd;
    float v = va + u.x * (vb - va) + u.y * (vc - va) + u.x * u.y * k;
    vec2 d = ga + u.x * (gb - ga) + u.y * (gc - ga) + u.x * u.y * (ga - gb - gc + gd)
           + du * (u.yx * k + vec2(vb - va, vc - va));
    return vec3(v, d);
}

// psi: `octaves` octaves, each half the size and half the height of the one before.
vec3 psi(vec2 q, float loop, int octaves)
{
    vec3 sum = vec3(0.0);
    float amp = 1.0, freq = 1.0;
    for (int o = 0; o < octaves; o++) {
        vec3 n = noise_d(q * freq + vec2(17.3, 5.9) * float(o), o, loop);
        sum += amp * vec3(n.x, n.yz * freq);
        amp *= 0.5;
        freq *= 2.0;
    }
    return sum;
}

vec2 curl(vec3 n) { return vec2(n.z, -n.y); }

// The stir: psi and its derivative at the midpoint of a step `stride` long back along psi's curl,
// which is what carries a place along the flow (q - stride x curl of this). The midpoint is found
// without the finest octave, which saves a quarter of the cost.
vec3 midstep(vec2 q, float loop, float stride)
{
    vec3 n0 = psi(q, loop, 2);
    return psi(q - 0.5 * stride * curl(n0), loop, 3);
}
