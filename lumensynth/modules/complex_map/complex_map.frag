// Complex map (#878): the frame as the complex plane, the picture read through a function of it.
// These maps keep angles (they are analytic), so a blob stays a blob however far it is bent, which
// Twirl and Kaleidoscope can't say. It only maps: Kaleidoscope folds through mirrors (its Polar
// reads by angle and distance) and Feedback's Log-polar feeds back.
//
// Places are px from the frame's top left, +x right, +y down (CODING_STANDARDS.md's shared
// contract), so an angle that grows turns clockwise. Each output pixel's place z is taken to the
// place in the picture it shows, g(z):
//   power      about the Center, u = (z - Center) / R, R the distance to the farthest corner:
//              g = (1 - Amount) u + Amount u^n, times R. u^n is worked out by multiplying, so there
//              is no branch cut. Between whole numbers of Power it is read at both and crossfaded,
//              so there is never a seam. The sum of two analytic functions is one, so every Amount
//              keeps angles.
//   inversion  u = (z - Center) / R, R half the frame's shorter side. g is the Riemann sphere
//              turned by Amount x half a turn about its real axis, (cos f u + i sin f) /
//              (i sin f u + cos f), f = Amount x a quarter turn: a Mobius map at every Amount, so
//              circles stay circles; the pole comes in from below; at 1 it is 1/u.
//   tunnel     log z, as the columns and rows of the picture: k = Copies x width / pi px a radian,
//              across = width/2 + k (angle from straight down), down = height/2 + k ln(r / R0)
//              - Flow's loops x 2 height, R0 = 0.35 x the shorter side. The picture is mirrored
//              to tile both ways, so there is no seam round or along; Flow's positive brings it
//              outward. Amount mixes the pixel's own place into that one.
//   mobius     a disk automorphism of the circle through the frame's corners, so no pole is in the
//              frame: what is at the Center is pulled to the To point (Amount: how far the point
//              has moved from the Center), the circle staying where it is. Each is kept 5% inside
//              the circle.
// The picture is read bilinearly (wires aren't filtered), each tap through the Edge (the Tunnel's
// tiles are mirrored already). Where the map shrinks the picture (a pixel spans more than FINE of
// its px, by the map's derivative) it takes several reads across the pixel: an analytic map's mean
// over them is its place at the middle, so shapes don't move. Spanning more, the reads are of the
// half-size copy, then of the eighth-size one (half.frag, eighth.frag), so up to 4 x 4 of them
// cover 32 px. Past that, near a pole, where the picture's many copies can't be told apart, it
// eases to the picture's mean (not past a Clamp or Black edge, where the far places don't repeat).
// Power 3 and under never spans enough for the copies, so it doesn't draw them.
// At Amount 0 each pixel is its own texel. No history and no clock, so it holds while Flow is 0.
// Any kind reads as its picture. Unplugged, transparent black.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float amount, center_x, center_y, power, copies, flow, to_x, to_y;
uniform int map;                        // power, inversion, tunnel, mobius
uniform int edge;                       // clamp, mirror, repeat, black

layout(location = 0) out vec4 picture;

const float PI = 3.14159265359;
const float INSIDE = 0.95;              // how near the circle Mobius's points may come
const float FAR = 1e6;                  // px: a place no further than this, so an index stays whole
const float FINE = 2.0;                 // the picture's px a pixel may span and still take one read
const float HALF_PAST = 3.0;            // spanning more, the half-size copy is read
const float EIGHTH_PAST = 8.0;          // spanning more, the eighth-size one
const vec2 FOG = vec2(24.0, 64.0);      // spanning this many, it starts to show the mean; then only it
const int GRID = 6;                     // the mean is of GRID x GRID reads of the smallest copy

int level = 0;                          // what look() reads: the picture, its half, its eighth

vec2 cmul(vec2 a, vec2 b) { return vec2(a.x * b.x - a.y * b.y, a.x * b.y + a.y * b.x); }

vec2 cdiv(vec2 a, vec2 b) { return cmul(a, vec2(b.x, -b.y)) / max(dot(b, b), 1e-12); }

int wrap(int i, int n)                  // i mod n, 0 .. n - 1 also below 0 (GLSL's % isn't defined there)
{
    return clamp(i - n * int(floor(float(i) / float(n))), 0, n - 1);
}

vec4 tap(ivec2 i, ivec2 size, int how)  // one source texel (GL's row order), through the edge mode
{
    if (how == 0) {
        i = clamp(i, ivec2(0), size - 1);
    } else if (how == 1) {
        ivec2 m = ivec2(wrap(i.x, 2 * size.x), wrap(i.y, 2 * size.y));
        i = ivec2(m.x >= size.x ? 2 * size.x - 1 - m.x : m.x, m.y >= size.y ? 2 * size.y - 1 - m.y : m.y);
    } else if (how == 2) {
        i = ivec2(wrap(i.x, size.x), wrap(i.y, size.y));
    } else if (any(lessThan(i, ivec2(0))) || any(greaterThanEqual(i, size))) {
        return vec4(0.0);
    }
    return lumen_picture(texelFetch(in_picture, i, 0), kind_picture);
}

// A smaller copy (1 / by of the canvas) at `at` (canvas px, GL's row order), through the edge mode.
// It folds at the canvas's edges: the copy is rounded up in size, so it may reach a few px past them.
vec4 copy_look(sampler2D copy, float by, vec2 at, int how)
{
    vec2 uv = at / resolution;
    if (how == 3 && (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))) return vec4(0.0);
    if (how == 1) uv = 1.0 - abs(mod(uv, 2.0) - 1.0);
    else if (how == 2) uv = fract(uv);
    else uv = clamp(uv, 0.0, 1.0);
    return texture(copy, uv * resolution / (by * vec2(textureSize(copy, 0))));
}

vec4 look(vec2 s, int how)              // the picture at s (px from the top left), between its texels
{
    vec2 size = resolution;
    vec2 at = clamp(vec2(s.x, size.y - s.y), -FAR, FAR);
    if (level == 1) return copy_look(pass_half, 2.0, at, how);
    if (level == 2) return copy_look(pass_eighth, 8.0, at, how);
    vec2 t = at - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    ivec2 n = ivec2(size);
    return mix(mix(tap(i, n, how), tap(i + ivec2(1, 0), n, how), f.x),
               mix(tap(i + ivec2(0, 1), n, how), tap(i + ivec2(1, 1), n, how), f.x), f.y);
}

vec2 raised(vec2 u, int n)              // u^n, by multiplying
{
    vec2 r = u;
    for (int k = 1; k < n; k++) r = cmul(r, u);
    return r;
}

vec4 powered(vec2 z, vec2 c)
{
    float far = length(max(c, resolution - c));
    vec2 u = (z - c) / far;
    float low = floor(power), part = power - low;
    vec4 a = look(c + far * mix(u, raised(u, int(low)), amount), edge);
    if (part == 0.0) return a;
    return mix(a, look(c + far * mix(u, raised(u, int(low) + 1), amount), edge), part);
}

float inversion_radius() { return 0.5 * min(resolution.x, resolution.y); }

vec2 turn_cos() { return vec2(cos(0.5 * PI * amount), 0.0); }

vec2 turn_sin() { return vec2(0.0, sin(0.5 * PI * amount)); }        // i sin f

vec4 inverted(vec2 z, vec2 c)
{
    float radius = inversion_radius();
    vec2 u = (z - c) / radius;
    vec2 co = turn_cos(), si = turn_sin();
    return look(c + radius * cdiv(cmul(co, u) + si, cmul(si, u) + co), edge);
}

float fold(float x, float side)         // x mirrored back and forth into 0 .. side
{
    return side - abs(mod(x, 2.0 * side) - side);
}

float tunnel_scale() { return copies * resolution.x / PI; }  // px of the picture a radian, round and along

vec4 tunnel(vec2 z, vec2 c)
{
    vec2 d = z - c;
    float k = tunnel_scale();
    float round_ = atan(d.x, d.y);                      // 0 straight down, growing to the right
    float out_ = log(max(length(d), 0.25) / (0.35 * min(resolution.x, resolution.y)));
    vec2 s = vec2(0.5 * resolution.x + k * round_,
                  0.5 * resolution.y + k * out_ - fract(flow) * 2.0 * resolution.y);
    s = vec2(fold(s.x, resolution.x), fold(s.y, resolution.y));
    return look(mix(z, s, amount), 0);
}

// The disk automorphism that takes a to 0: (u - a) / (1 - conj(a) u), and its inverse, 0 to a.
vec2 to_middle(vec2 u, vec2 a) { return cdiv(u - a, vec2(1.0, 0.0) - cmul(vec2(a.x, -a.y), u)); }

vec2 from_middle(vec2 w, vec2 a) { return cdiv(w + a, vec2(1.0, 0.0) + cmul(vec2(a.x, -a.y), w)); }

vec2 kept_inside(vec2 a)
{
    float r = length(a);
    return r > INSIDE ? a * (INSIDE / r) : a;
}

// Mobius's two points in the circle: what is at the Center (point) is shown at to.
void pulled(vec2 c, out vec2 point, out vec2 to)
{
    vec2 middle = 0.5 * resolution;
    point = kept_inside((c - middle) / length(middle));
    to = kept_inside((mix(c, vec2(to_x, to_y) * resolution, amount) - middle) / length(middle));
}

vec4 mobius(vec2 z, vec2 c)
{
    vec2 middle = 0.5 * resolution;
    float radius = length(middle);
    vec2 point, to;
    pulled(c, point, to);
    vec2 u = (z - middle) / radius;
    return look(middle + radius * from_middle(to_middle(u, to), point), edge);
}

vec4 mapped(vec2 z, vec2 c)             // the map's one read for the place z
{
    if (map == 0) return powered(z, c);
    if (map == 1) return inverted(z, c);
    if (map == 2) return tunnel(z, c);
    return mobius(z, c);
}

float spanned(vec2 z, vec2 c)           // how many of the picture's px a pixel at z spans: |g'|
{
    if (map == 0) {                     // (a bound on it: the plain part and the power's)
        float far = length(max(c, resolution - c)), n = ceil(power);
        return 1.0 - amount + amount * n * pow(max(length(z - c) / far, 1e-6), n - 1.0);
    }
    if (map == 1) {                     // the turn's determinant is 1, so 1 / |its denominator|^2
        vec2 under = cmul(turn_sin(), (z - c) / inversion_radius()) + turn_cos();
        return 1.0 / max(dot(under, under), 1e-12);
    }
    if (map == 2) return 1.0 - amount + amount * tunnel_scale() / max(length(z - c), 0.25);
    vec2 point, to;
    pulled(c, point, to);
    vec2 u = (z - 0.5 * resolution) / length(0.5 * resolution);
    vec2 first = vec2(1.0, 0.0) - cmul(vec2(to.x, -to.y), u);
    vec2 second = vec2(1.0, 0.0) + cmul(vec2(point.x, -point.y), to_middle(u, to));
    return (1.0 - dot(to, to)) * (1.0 - dot(point, point)) / max(dot(first, first) * dot(second, second), 1e-12);
}

vec4 mean_colour()                      // the picture's, the same for every pixel
{
    vec4 sum = vec4(0.0);
    for (int j = 0; j < GRID; j++)
        for (int i = 0; i < GRID; i++)
            sum += texture(pass_eighth, (vec2(i, j) + 0.5) / float(GRID));
    return sum / float(GRID * GRID);
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    if (amount == 0.0) {
        picture = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
        return;
    }
    vec2 z = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);
    vec2 c = vec2(center_x, center_y) * resolution;
    float span = spanned(z, c);
    bool repeats = map == 2 || edge == 1 || edge == 2;      // the far places are more copies
    float fog = repeats ? smoothstep(FOG.x, FOG.y, span) : 0.0;
    level = span > EIGHTH_PAST ? 2 : span > HALF_PAST ? 1 : 0;
    float apart = level == 2 ? 8.0 : 2.0;                   // the reads are no further apart than this, px
    int n = span > FINE ? int(clamp(ceil(span / apart), 2.0, 4.0)) : 1;
    vec4 sum = vec4(0.0);
    if (fog < 1.0) {
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
                sum += mapped(z + (vec2(i, j) + 0.5) / float(n) - 0.5, c);
        sum /= float(n * n);
    }
    picture = fog > 0.0 ? mix(sum, mean_colour(), fog) : sum;
}
