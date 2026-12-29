// Geometry: crops and moves a Picture. Each output pixel is mapped back into the source (an inverse
// mapping), in this order:
//   position -> rotate (rotate + spin) -> scale (uniform x per axis), about the pivot;
//   the mirror fold; tiling; flips; then the crop, and the edge mode for what falls outside it.
// As every renderer here (CODING_STANDARDS.md, the shared contract): +x moves right, +y moves
// down and a positive angle turns clockwise. Positions and the pivot are frame-relative (the
// pivot 0..1 from the top-left, centre by default), and spin is the host's accumulated turns (a
// rate per bar of the master clock). Rotate is against the canvas: setting it folds spin's turns
// into it and starts spin again from 0 (manifest "absorbs"), so rotate 0 is upright. Weight
// (inertia on position, rotate and scale) is the host's motion: the shader never sees it. Turning is done in pixels,
// so it keeps the frame's aspect. The source is read bilinearly, each tap through the edge
// mode. At the defaults every output pixel reads its own source pixel. Any kind reads as its
// picture. The kaleidoscope mirror is retired (manifest "retired_choices"): the Kaleidoscope
// module took it over (scoobiekw/MagicLumenSynth#586), and it is kept, as it was, for the
// patches that have it.
//
// The crop (#984) cuts a share of the source from each side, as it comes in, so it travels with the
// picture: the edge mode then says what is past the new edges, made from what is left. An edge may
// lie inside a texel, so a crop glides without stepping: with edge black that texel is drawn by
// the share of it that is kept; the others read what is left, never closer to an edge than half a
// texel, and repeat crossfades across its seam, a texel wide. Edge zoom keeps the frame inside
// what is left: position, turn and scale are done as on a whole picture, then it zooms in only as far
// as they need to stay inside the crop's own edges, and at position 0 the crop's middle is in the
// frame's middle. Tiles, quad flipped and the kaleidoscope spread the frame over the whole of a
// picture, so what is left fills it first, by the smaller of the two shares kept, its middle shown.
// Sides that meet or cross leave nothing.
//
// With every value neutral (the manifest's "rests", scoobiekw/MagicLumenSynth#887: nothing cropped,
// flipped, moved, turned, scaled, mirrored or tiled; the pivot and the edge mode then change nothing) the
// picture is the input's texel as it came, bit for bit: the host then runs no pass and passes the
// input on, and this pass, where it still draws (at Half size, on another kind, in a loop), must
// give the same. The mapping itself lands a rounding off the pixel's centre, which bleeds a
// neighbour in by as much.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float crop_left, crop_right, crop_top, crop_bottom;    // shares of the source, 0..1
uniform int flip_h, flip_v;
uniform float position_x, position_y, rotate, spin;
uniform float scale, scale_x, scale_y, pivot_x, pivot_y;
uniform int mirror;                     // off, left_to_right, right_to_left, top_to_bottom, bottom_to_top, quad, quad_flipped,
                                        // kaleidoscope
uniform float segments;
uniform float tiles;
uniform int edge;                       // black, clamp, repeat, mirror, zoom

layout(location = 0) out vec4 picture;

const float TAU = 6.28318530718;
const int FAR = 8192;                   // pictures, even: added before a %, which GLSL doesn't define below 0

vec2 turn(vec2 v, float a)
{
    float c = cos(a), s = sin(a);
    return vec2(c * v.x - s * v.y, s * v.x + c * v.y);
}

vec4 tap(ivec2 i, ivec2 size)           // one source texel, through the edge mode
{
    if (edge == 0) {
        if (any(lessThan(i, ivec2(0))) || any(greaterThanEqual(i, size))) return vec4(0.0);
    } else if (edge == 1 || edge == 4) {        // zoom: nothing is outside but a tap's half pixel
        i = clamp(i, ivec2(0), size - 1);
    } else if (edge == 2) {
        i = (i + FAR * size) % size;
    } else {
        ivec2 m = (i + FAR * size) % (2 * size);
        i = ivec2(m.x >= size.x ? 2 * size.x - 1 - m.x : m.x, m.y >= size.y ? 2 * size.y - 1 - m.y : m.y);
    }
    return lumen_picture(texelFetch(in_picture, i, 0), kind_picture);
}

// The source between two points of it (texels, GL's y up): a bilinear read at any point
vec4 bilinear(vec2 p, ivec2 size)
{
    vec2 t = p - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    return mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
               mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}

// Edge black on a crop: one texel, by the share of it that lies between lo and hi
vec4 kept(ivec2 i, ivec2 size, vec2 lo, vec2 hi)
{
    vec2 k = clamp(min(vec2(i) + 1.0, hi) - max(vec2(i), lo), 0.0, 1.0);
    return tap(i, size) * (k.x * k.y);
}

// A read of what is left between lo and hi, held half a texel inside it (in its middle where it
// is under a texel across)
vec4 held(vec2 p, vec2 lo, vec2 hi, ivec2 size)
{
    vec2 middle = 0.5 * (lo + hi);
    return bilinear(clamp(p, min(lo + 0.5, middle), max(hi - 0.5, middle)), size);
}

// The cropped source at p (texels): what is left, and past its edges what the edge mode makes of it
vec4 cropped(vec2 p, vec2 lo, vec2 hi, ivec2 size)
{
    if (edge == 0) {
        vec2 t = p - 0.5;
        ivec2 i = ivec2(floor(t));
        vec2 f = t - floor(t);
        return mix(mix(kept(i, size, lo, hi), kept(i + ivec2(1, 0), size, lo, hi), f.x),
                   mix(kept(i + ivec2(0, 1), size, lo, hi), kept(i + ivec2(1, 1), size, lo, hi), f.x), f.y);
    }
    vec2 across = hi - lo;
    if (edge == 3) {                            // mirror: folded back and forth into what is left
        vec2 u = mod(p - lo, 2.0 * across);
        return held(lo + min(u, 2.0 * across - u), lo, hi, size);
    }
    if (edge != 2) return held(p, lo, hi, size);        // clamp; zoom, whose p is inside already
    vec2 u = mod(p - lo, across);                       // repeat
    bvec2 first = lessThan(u, vec2(0.5)), last = greaterThan(u, across - 0.5);
    if (!any(first) && !any(last)) return held(lo + u, lo, hi, size);
    // across the seam: from the last texel of one tile to the first of the next, a texel wide
    vec2 a = u, b = u, g = vec2(0.0);
    for (int k = 0; k < 2; k++) {
        if (!first[k] && !last[k]) continue;
        a[k] = across[k] - 0.5;
        b[k] = 0.5;
        g[k] = first[k] ? u[k] + 0.5 : u[k] - (across[k] - 0.5);
    }
    return mix(mix(held(lo + a, lo, hi, size), held(lo + vec2(b.x, a.y), lo, hi, size), g.x),
               mix(held(lo + vec2(a.x, b.y), lo, hi, size), held(lo + b, lo, hi, size), g.x), g.y);
}

// Edge zoom: how much further in the picture must be for the frame, moved, turned and scaled as it
// is, to lie within `within` of its middle (shares of the source either side: a half for the whole
// of it): the frame's place in the source is a turned rectangle, and the box round it must fit. It
// zooms about the source's middle, so any position has an answer (one frame's pan: 3x).
float needed(vec2 res, vec2 pivot, vec2 sized, float angle, vec2 within)
{
    vec2 a = turn(vec2(0.5 * res.x / sized.x, 0.0), angle), b = turn(vec2(0.0, 0.5 * res.y / sized.y), angle);
    vec2 reach = (abs(a) + abs(b)) / res;
    vec2 middle = (turn((0.5 * res - pivot) / sized, angle) + pivot) / res - vec2(position_x, -position_y) - 0.5;
    vec2 z = (abs(middle) + reach) / within;
    return max(1.0, max(z.x, z.y));
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    bool crops = crop_left > 0.0 || crop_right > 0.0 || crop_top > 0.0 || crop_bottom > 0.0;
    bool moves = !(flip_h == 0 && flip_v == 0 && position_x == 0.0 && position_y == 0.0 && rotate == 0.0 && spin == 0.0
            && scale == 1.0 && scale_x == 1.0 && scale_y == 1.0 && mirror == 0 && tiles == 1.0);
    if (!crops && !moves) {
        picture = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
        return;                         // neutral: every pixel its own source pixel (the manifest's "rests")
    }
    vec2 res = resolution;
    ivec2 size = ivec2(res);
    // what the crop keeps, in texels (GL's y runs up, so the bottom is the low y)
    vec2 lo = vec2(crop_left, crop_bottom) * res, hi = res - vec2(crop_right, crop_top) * res;
    if (crops) {
        if (any(lessThan(hi - lo, vec2(1e-3)))) { picture = vec4(0.0); return; }        // met or crossed
        if (!moves && edge != 4) {              // only cropped: each pixel reads its own place, exactly
            picture = cropped(gl_FragCoord.xy, lo, hi, size);
            return;
        }
    }
    // position -> rotate -> scale about the pivot, undone for this output pixel
    // (GL's y runs up: the contract's y is flipped into it)
    vec2 pivot = vec2(pivot_x, 1.0 - pivot_y) * res;
    vec2 sized = scale * vec2(scale_x, scale_y);
    float angle = (rotate / 360.0 + spin) * TAU;
    vec2 d = turn((gl_FragCoord.xy - pivot) / sized, angle);      // undoing a clockwise turn: counter-clockwise in GL
    vec2 s = (d + pivot - vec2(position_x, -position_y) * res) / res;    // 0..1 across the source
    // tiles, quad flipped and the kaleidoscope reach every part of the picture, however near its
    // middle the frame is: there a zoom can't keep them inside a crop, so what is left fills it first
    bool all_over = tiles != 1.0 || mirror >= 6;
    if (edge == 4) {
        vec2 within = crops && !all_over ? 0.5 * (hi - lo) / res : vec2(0.5);
        s = (s - 0.5) / needed(res, pivot, sized, angle, within) + 0.5;
    }
    // the mirror fold
    if (mirror == 1 && s.x > 0.5) s.x = 1.0 - s.x;
    else if (mirror == 2 && s.x < 0.5) s.x = 1.0 - s.x;
    else if (mirror == 3 && s.y < 0.5) s.y = 1.0 - s.y;
    else if (mirror == 4 && s.y > 0.5) s.y = 1.0 - s.y;
    else if (mirror == 5) {
        if (s.x > 0.5) s.x = 1.0 - s.x;
        if (s.y < 0.5) s.y = 1.0 - s.y;
    } else if (mirror == 6) {                   // quad, each quarter turned round: the source's top-left
        vec2 a = abs(s - 0.5);                  // corner meets at the centre, its middle in the corners;
        if (a.x <= 0.5) s.x = a.x; else s.x = 0.5 - a.x;      // past the frame it folds as quad does,
        if (a.y <= 0.5) s.y = 1.0 - a.y; else s.y = 0.5 + a.y; // so the edge mode fills it the same
    } else if (mirror == 7) {                   // wedges about the centre: the first starts straight up
        vec2 p = (s - 0.5) * res;               // and turns left; each is mirrored into it
        float wedge = TAU / segments;
        float a = mod(atan(p.y, p.x) - TAU / 4.0, wedge);
        if (a > wedge / 2.0) a = wedge - a;
        s = turn(vec2(length(p), 0.0), a + TAU / 4.0) / res + 0.5;
    }
    // tiling: the frame holds tiles x tiles copies; outside them the edge mode still applies
    s *= tiles;
    s -= clamp(floor(s), 0.0, tiles - 1.0);
    // flips
    if (flip_h == 1) s.x = 1.0 - s.x;
    if (flip_v == 1) s.y = 1.0 - s.y;
    if (crops) {
        vec2 p = s * res;               // where in the source, in texels
        if (edge == 4) {                // zoom: the source's middle is the crop's
            vec2 share = (hi - lo) / res;
            p = 0.5 * (lo + hi) + (p - 0.5 * res) * (all_over ? min(share.x, share.y) : 1.0);
        }
        picture = cropped(p, lo, hi, size);
        return;
    }
    // bilinear, each tap through the edge mode
    vec2 t = s * res - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    picture = mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
                  mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}
