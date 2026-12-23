// Watercolour's own pass (Watercolour.glsl has the washes): the wash read back at full size and
// given watercolour's effects, after Bousseau, Kaplan, Thollot and Sillion, "Interactive watercolor
// rendering with temporal coherence and abstraction" (NPAR 2006), section 4.1. Each effect changes
// the pigment's density d, which changes a colour C (as displayed: sRGB-encoded, un-premultiplied,
// as Color grades it) by their
//   C' = C (1 - (1 - C)(d - 1))
// so d = 1 leaves it, d = 2 squares it, as a second layer of the same pigment would, and d = 0
// thins it toward the paper. A layer of intensity T (0..1) with an amount beta adds beta (T - 0.5)
// to d. Past 2 the formula would turn dark colours negative, so what is left over is laid as a
// third layer (d = 3: C^4), and d stops at 0 and 3. White, and light over 1, has no pigment to
// thicken and stays.
//
// Places are in frame heights from the frame's centre, +x right, +y down (CODING_STANDARDS.md's
// shared contract). At each pixel:
//   Paper        a sheet made here (a module can't load a scan): gradient noise in PAPER_OCTAVES
//                octaves from PAPER_SCALE frame heights down, most of it fine tooth (PAPER_TOOTH),
//                its height 0..1 about 0.5. It is the instance's own (its seed) and stays put
//                while the picture moves under it, as a picture on a surface (the paper calls it
//                the shower door effect)
//   Wobble       the wash is read at an offset: Wobble frame heights at most, along the paper's
//                slope (of its two coarsest octaves, squashed so it never passes 1), so edges go ragged
//   Rim          edge darkening: d rises by Rim x the wash's gradient there, |left - right| +
//                |up - down| a RIM_REACH apart (one wash texel at least), the mean of the channels,
//                of the wash as it would show on white paper, so a wash's edge on bare paper
//                gets its rim too
//   Granulation  pigment dispersion: a fine noise layer (GRANULE_SCALE frame heights, two octaves)
//   Pooling      turbulent flow: a large, slow layer (POOL_SCALE, two octaves) of flow noise (Perlin
//                and Neyret 2001), as Thin film's: each lattice point's gradient turns a whole
//                number of turns as Drift's position goes once round its loop (60 s of position a
//                loop, Drift in loops/min), so it drifts and comes back to itself exactly
//   Grain        the paper's height as a layer, upside down: pigment settles in its hollows
//   Dry brush    the paper's high points are left bare: above a height that falls from 1 (none)
//                to 1 - DRY_DEPTH as Dry brush rises, over DRY_EDGE of height
//   Paper        what is under the pigment: at 0 nothing (the wash's alpha, less what Dry brush
//                bared), at 1 paper white, opaque
// With every effect at 0 the output is the wash. Out linear and premultiplied, as wires carry it.
// Unplugged, transparent black.
layout(location = 0) out vec4 picture;

const float TAU = 6.28318530718;
const int PAPER_OCTAVES = 4;
const float PAPER_SCALE = 0.03;         // the paper's largest lumps, in frame heights
const float PAPER_TOOTH[4] = float[4](0.2, 0.5, 1.0, 0.9);     // each octave's share: mostly fine tooth
const float PAPER_SPREAD = 0.69;        // the noise's sum to height: 2 sigma reaches 0 and 1
const float RIM_REACH = 0.003;          // how far apart the rim's reads are, in frame heights
const float GRANULE_SCALE = 0.006;
const float POOL_SCALE = 0.3;
const float LAYER_SPREAD = 1.3;         // two octaves' sum to a layer's intensity, likewise
const float SECONDS_A_LOOP = 60.0;      // Drift's position (loops/min x s) a loop
const float DRY_DEPTH = 0.55, DRY_EDGE = 0.08;
const int GRANULES = 8, POOLS = 16;     // the layers' own lattices (the paper's octaves are 0 ..)

// pcg3d (Jarzynski and Olano 2020): two random numbers in [0, 1) for a lattice point, a lattice
// and the instance's seed.
vec2 lattice_random(ivec2 cell, int lattice)
{
    uvec3 v = uvec3(uvec2(cell + 65536), uint(lattice) * 747796405u + uint(seed));
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return vec2(v.xy >> 8u) / 16777216.0;
}

// A lattice point's gradient: a random direction, turned `turn` turns, either way.
vec2 gradient(ivec2 cell, int lattice, float turn)
{
    vec2 r = lattice_random(cell, lattice);
    float a = TAU * fract(r.x + (r.y < 0.5 ? -turn : turn));
    return vec2(cos(a), sin(a));
}

// Gradient noise and its derivative (value, d/dx, d/dy), quintic fade (Quilez's form).
vec3 noise_d(vec2 q, int lattice, float turn)
{
    ivec2 i = ivec2(floor(q));
    vec2 f = q - floor(q);
    vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
    vec2 ga = gradient(i, lattice, turn), gb = gradient(i + ivec2(1, 0), lattice, turn);
    vec2 gc = gradient(i + ivec2(0, 1), lattice, turn), gd = gradient(i + ivec2(1, 1), lattice, turn);
    float va = dot(ga, f), vb = dot(gb, f - vec2(1.0, 0.0));
    float vc = dot(gc, f - vec2(0.0, 1.0)), vd = dot(gd, f - vec2(1.0, 1.0));
    float k = va - vb - vc + vd;
    float v = va + u.x * (vb - va) + u.y * (vc - va) + u.x * u.y * k;
    vec2 d = ga + u.x * (gb - ga) + u.y * (gc - ga) + u.x * u.y * (ga - gb - gc + gd)
           + du * (u.yx * k + vec2(vb - va, vc - va));
    return vec3(v, d);
}

// The paper at p: its height (0..1), and its slope across its largest lumps (the two coarsest
// octaves', per lump), which is what the wash wobbles along.
vec3 paper_at(vec2 p)
{
    float height = 0.0, freq = 1.0;
    vec2 slope = vec2(0.0);
    for (int o = 0; o < PAPER_OCTAVES; o++) {
        vec3 n = noise_d(p / PAPER_SCALE * freq + vec2(17.3, 5.9) * float(o), o, 0.0);
        height += PAPER_TOOTH[o] * n.x;
        if (o < 2) slope += n.yz;
        freq *= 2.0;
    }
    return vec3(clamp(0.5 + PAPER_SPREAD * height, 0.0, 1.0), slope);
}

// A pigment layer's intensity T at p (0..1, 0.5 on average): two octaves of noise from `scale`
// frame heights down, the second turning twice as fast.
float layer_at(vec2 p, float scale, int lattice, float loop)
{
    vec2 q = p / scale;
    float sum = noise_d(q, lattice, loop).x + 0.5 * noise_d(2.0 * q + vec2(17.3, 5.9), lattice + 1, 2.0 * loop).x;
    return clamp(0.5 + LAYER_SPREAD * sum, 0.0, 1.0);
}

vec4 wash_at(vec2 q)                    // q in px, as gl_FragCoord; linear, premultiplied
{
    return texture(pass_wash, q / (2.0 * wash_size()));
}

vec3 encode(vec3 c)                     // linear -> sRGB, light over 1 kept
{
    c = max(c, 0.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

vec3 decode(vec3 c)                     // sRGB -> linear
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec3 on_paper(vec4 v)                   // the wash as it would show on white paper, as displayed
{
    return encode(v.rgb + (1.0 - v.a));
}

vec3 layered(vec3 c, float d)           // the paper's formula, for d 0 .. 2
{
    return c * (1.0 - (1.0 - min(c, 1.0)) * (d - 1.0));
}

vec3 pigment(vec3 c, float d)           // a colour as displayed, at density d
{
    d = clamp(d, 0.0, 3.0);
    c = layered(c, min(d, 2.0));
    return d > 2.0 ? layered(c, d - 1.0) : c;
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec2 res = resolution;
    vec2 p = (vec2(gl_FragCoord.x, res.y - gl_FragCoord.y) - 0.5 * res) / res.y;

    vec3 sheet = paper_at(p);
    float height = sheet.x;
    vec2 lean = sheet.yz / sqrt(1.0 + dot(sheet.yz, sheet.yz));        // its length under 1
    vec2 at = gl_FragCoord.xy + wobble * res.y * vec2(lean.x, -lean.y);    // GL's y runs up

    vec4 v = wash_at(at);
    float d = 1.0;
    if (rim > 0.0) {
        float reach = max(RIM_REACH * res.y, 2.0);
        vec3 change = abs(on_paper(wash_at(at - vec2(reach, 0.0))) - on_paper(wash_at(at + vec2(reach, 0.0))))
                    + abs(on_paper(wash_at(at - vec2(0.0, reach))) - on_paper(wash_at(at + vec2(0.0, reach))));
        d += rim * dot(change, vec3(1.0 / 3.0));
    }
    if (granulation > 0.0) d += granulation * (layer_at(p, GRANULE_SCALE, GRANULES, 0.0) - 0.5);
    if (pooling > 0.0) d += pooling * (layer_at(p, POOL_SCALE, POOLS, fract(drift / SECONDS_A_LOOP)) - 0.5);
    d += grain * (0.5 - height);

    vec3 c = pigment(v.a > 0.0 ? encode(v.rgb / v.a) : vec3(0.0), d);
    float bare = dry_brush > 0.0 ? smoothstep(0.0, DRY_EDGE, height - (1.0 - DRY_DEPTH * dry_brush)) : 0.0;
    float cover = v.a * (1.0 - bare);
    picture = vec4(decode(c) * cover + paper * (1.0 - cover), cover + paper * (1.0 - cover));
}
