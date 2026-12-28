// Iris.glsl: the camera's aperture (scoobiekw/MagicLumenSynth#802), shared by what draws it: the
// bokeh of Depth of field (#803) and the ghosts of Flare (#804). reference/iris.py is its NumPy
// twin (tests/test_lumensynth_iris.py).
//
// Adapted from Stoatworks Labs' work (MIT; the permission notice is in THIRD_PARTY_NOTICES.md),
// Copyright (c) 2026 Stoatworks Labs:
//   https://github.com/stoatworks-labs/hyacinth @ 2fce194: source/Shaders.cpp (kIris: shapeSd,
//     the flip in front of focus), source/Iris.cpp (keeping a disc's light whatever its shape)
//   https://github.com/stoatworks-labs/gaffer @ 9c7328f: source/Shaders.cpp (the area
//     normalisation, the polygon mapping of the golden-angle spiral, its ang + pi rule)
// Not taken: hyacinth's star and heart (Inigo Quilez's SDFs, no licence stated).
//
// Call irisSet() once, at the start of main(), then ask.
//
// Coordinates are a fragment shader's own: +x right, +y UP (gl_FragCoord's), in radii of the
// circle of confusion, the aperture's centre at 0. Angles are radians from +x towards +y.
// A CoC is signed, positive in front of focus (nearer than what is in focus).
//
// The aperture's area is pi at every Blades and Blade curve: the area of the disc of radius 1,
// so changing the shape changes what a highlight looks like, not how much the picture blurs. A
// polygon's corners therefore reach past 1 (irisReach(): 1.56 for a triangle).

const float LUMEN_IRIS_PI = 3.14159265358979;
const float LUMEN_IRIS_GOLDEN = 2.39996322972865;   // the golden angle, pi (3 - sqrt 5)

int lumen_iris_blades = 0;          // 3 .. 12; under 3, round
float lumen_iris_curve = 0.0;
float lumen_iris_corner = 0.0;      // the angle of one corner
float lumen_iris_inradius = 1.0;    // cos(pi / N): the polygon's, at circumradius 1
float lumen_iris_scale = 1.0;       // the circumradius that gives the shape area pi

// The boundary's distance at circumradius 1, `off` radians from the nearest edge's normal: the
// straight edge at Blade curve 0, the circle at 1, and between them the zero of the two
// distances mixed (hyacinth's shapeSd).
float lumen_iris_edge(float off)
{
    float c = lumen_iris_curve;
    return mix(lumen_iris_inradius, 1.0, c) / mix(cos(off), 1.0, c);
}

// The angle off the nearest edge's normal, -pi/N .. pi/N (0 the middle of an edge).
float lumen_iris_off(float angle)
{
    float blade = 2.0 * LUMEN_IRIS_PI / float(lumen_iris_blades);
    return mod(angle - lumen_iris_corner, blade) - 0.5 * blade;
}

// `blades` 3 .. 12, or under 3 for a round aperture; `curve` (Blade curve) 0 straight .. 1 a
// circle; `turn` (Iris rotate) in radians, clockwise on screen. At turn 0 a corner points up.
void irisSet(int blades, float curve, float turn)
{
    lumen_iris_blades = blades < 3 ? 0 : min(blades, 12);
    lumen_iris_curve = clamp(curve, 0.0, 1.0);
    lumen_iris_corner = 0.5 * LUMEN_IRIS_PI - turn;
    lumen_iris_inradius = 1.0;
    lumen_iris_scale = 1.0;
    if (lumen_iris_blades == 0) return;
    float x = LUMEN_IRIS_PI / float(lumen_iris_blades);     // half a blade's angle
    lumen_iris_inradius = cos(x);
    // The area at circumradius 1 is N x the integral of edge(off)^2 over 0 .. pi/N. Five-point
    // Gauss-Legendre: within 3e-5 of it at every N and curve.
    float a = lumen_iris_edge(0.5 * x);
    float b1 = lumen_iris_edge(0.5 * x * (1.0 - 0.5384693101)), b2 = lumen_iris_edge(0.5 * x * (1.0 + 0.5384693101));
    float d1 = lumen_iris_edge(0.5 * x * (1.0 - 0.9061798459)), d2 = lumen_iris_edge(0.5 * x * (1.0 + 0.9061798459));
    float area = float(lumen_iris_blades) * 0.5 * x
               * (0.5688888889 * a * a + 0.4786286705 * (b1 * b1 + b2 * b2) + 0.2369268851 * (d1 * d1 + d2 * d2));
    lumen_iris_scale = sqrt(LUMEN_IRIS_PI / area);
}

// The furthest the aperture reaches from its centre, >= 1: for bounding tests and loop reaches.
float irisReach()
{
    return lumen_iris_scale;
}

// The boundary's distance from the centre towards `angle`, behind focus.
float irisRadius(float angle)
{
    if (lumen_iris_blades == 0) return 1.0;
    return lumen_iris_scale * lumen_iris_edge(lumen_iris_off(angle));
}

// The aperture's signed distance at u, negative inside, as it shows behind focus. Exact across
// an edge; past a corner it reads less than the true distance, which antialiasing doesn't see.
float irisSd(vec2 u)
{
    float r = length(u);
    if (lumen_iris_blades == 0) return r - 1.0;
    r /= lumen_iris_scale;
    float across = r > 0.0 ? r * cos(lumen_iris_off(atan(u.y, u.x))) : 0.0;    // the max over the edges' normals
    float poly = across - lumen_iris_inradius;
    return lumen_iris_scale * mix(poly, r - 1.0, lumen_iris_curve);
}

// u as the disc of a point with this CoC shows it: in front of focus the cone of light has not
// yet crossed, and the aperture shows turned half round. irisSd(irisFlip(u, coc)) is that disc.
vec2 irisFlip(vec2 u, float coc)
{
    return coc > 0.0 ? -u : u;
}

// The gather's side of it (scatter as gather): a source sample towards `angle` from this pixel,
// with a CoC of `coc`, reaches it when it is nearer than |coc| x this. The pixel lies the
// opposite way from the source (gaffer's ang + pi), and the flip turns that round again in front.
float irisScatterRadius(float angle, float coc)
{
    return irisRadius(coc > 0.0 ? angle : angle + LUMEN_IRIS_PI);
}

// The angle of sample i of a golden-angle spiral. With radius sqrt((i + 0.5) / n) x
// irisSpiralRadius(angle), the n samples cover the aperture's shape, each standing for 1/n of the
// unit disc's area times that radius squared. Weigh each by that area: they lie closer together
// where the shape reaches less far.
float irisSpiralAngle(int i)
{
    return (float(i) + 0.5) * LUMEN_IRIS_GOLDEN;
}

// How far a gather places its samples towards `angle`: as far as a source there can reach from,
// on either side of focus. With an even count that is the aperture itself; with an odd one, the
// aperture and its flip together.
float irisSpiralRadius(float angle)
{
    return max(irisRadius(angle), irisRadius(angle + LUMEN_IRIS_PI));
}
