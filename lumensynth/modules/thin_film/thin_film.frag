// Thin film (#763): a soap film that drains and swirls, as the optical path difference its
// thickness makes, for Interference's Path. Stateless: each frame works the film out afresh from
// the parameters and Speed's accumulated position, so there is nothing to reset and it loops.
//
// Places are in frame heights from the frame's centre, +x right, +y down (CODING_STANDARDS.md's
// shared contract: a positive angle turns clockwise). At each pixel p:
//   1. The stir point's vortex: p turns back about the point (Stir X, Stir Y, 0..1 from the
//      top-left) by Stir strength x 1.5 turns x exp(-(r / Stir size)^2), r the distance from it,
//      so the film there shows turned clockwise (Stir strength > 0). No wake: it moves with the point.
//   2. The swirl: p is carried back along a flow, the curl of a three-octave gradient noise psi
//      at the Scale set (q = p / Scale), in a midpoint step of Swirl x 0.35 Scale (the midpoint
//      found from psi's first two octaves, which saves a quarter of the cost). Swirl is
//      field-driven: a field wired into it (the Stir field) adds swirl where it is bright.
//      Each lattice point's gradient turns a whole number of turns (+-1, +-2, +-3 by octave) as
//      Speed's position goes once round its loop (60 s of position a loop, Speed in loops/min):
//      flow noise (Perlin and Neyret 2001) that comes back to itself exactly, so the film loops.
//   3. The gravity wedge at the carried point: thickness x (1 + Drain x s), s running from -1 at
//      the frame's highest point to +1 at its lowest along the Gravity angle (0: down the frame),
//      times (1 + 0.6 Swirl x psi) there, so a film that doesn't drain is stirred too; never
//      below 0. With Swirl and the stir at 0 it is the plain wedge, whose mean over the frame is
//      the Thickness.
// Output: the path difference 2 x 1.33 x thickness (soapy water's index) as a grey picture in
// micrometres (1.0 = 1000 nm), alpha 1, so Interference's Path reads it in nm at its default
// Path scale (1000 nm). Picture wires are float, so the values above 1 come through.
uniform float thickness, drain, gravity_angle, swirl, scale, speed;
uniform float stir_x, stir_y, stir_strength, stir_size;

layout(location = 0) out vec4 o_path;

const float N_FILM = 1.33;              // soapy water
const float SECONDS_A_LOOP = 60.0;      // Speed's position (loops/min x s) a loop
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

void main()
{
    vec2 res = resolution;
    vec2 p = (vec2(gl_FragCoord.x, res.y - gl_FragCoord.y) - 0.5 * res) / res.y;

    // 1. the stir point's vortex
    vec2 c = (vec2(stir_x, stir_y) - 0.5) * res / res.y;
    vec2 d = p - c;
    float size = max(stir_size, 1e-4);
    float turn = TAU * 1.5 * stir_strength * exp(-dot(d, d) / (size * size));
    float ct = cos(turn), st = sin(turn);
    p = c + vec2(ct * d.x + st * d.y, -st * d.x + ct * d.y);       // turned back (anticlockwise on screen)

    // 2. the swirl: carried back along the flow, two midpoint steps
    float stir = max(drive_swirl(swirl), 0.0);
    float loop = fract(speed / SECONDS_A_LOOP);
    float sc = max(scale, 1e-3);
    vec2 q = p / sc;
    float stride = 0.35 * stir;
    vec3 n0 = psi(q, loop, 2);                                      // the midpoint: without the finest octave
    vec3 n1 = psi(q - 0.5 * stride * curl(n0), loop, 3);
    p -= stride * sc * curl(n1);

    // 3. the gravity wedge
    float a = radians(gravity_angle);
    vec2 down = vec2(-sin(a), cos(a));                              // 0: +y; turning clockwise on screen
    float reach = 0.5 * (abs(down.x) * res.x / res.y + abs(down.y));  // the frame's half-extent that way
    float s = dot(p, down) / reach;
    float h = max(thickness * (1.0 + drain * s) * (1.0 + 0.6 * stir * n1.x), 0.0);

    o_path = vec4(vec3(2.0 * N_FILM * h / 1000.0), 1.0);
}
