// Colour map (scoobiekw/MagicLumenSynth#871): gives each pixel a colour from a ramp by its
// brightness, so every level of the picture takes its own colour and the colours can walk
// through it. One pass, one read a pixel.
//
// Brightness is the picture over black as displayed: Rec.709's weights on its sRGB-encoded
// values (LumenKey.glsl's reading, as the Key and the Luma key take it), 0 at black, 1 at white.
// Where a pixel sits in the ramp, in cycles of it:
//   place = Cycles x brightness + Shift + Cycle
// Shift is field-driven, so a wire moves the place per pixel; Cycle is a rate, so `cycle` is how
// many cycles it has walked so far. Past the end of a cycle the picture solarises, in one of two
// ways. With Fold every second cycle runs the ramp backwards, so the colours turn round at each
// cycle's end and there is no seam, on any ramp at any Cycles; the picture then comes round every
// two cycles of Shift or Cycle, not one. Without it each cycle starts the ramp again, its last
// colour hard against its first. Up to the end of the first cycle the two are the same. White is
// the end of the last cycle, not the start of the next (brightness stops just under 1).
//
// The ramps. Spectrum is the hue circle in displayed values (red, yellow, green, cyan, blue,
// magenta and round to red), so it has no seam. Every other ramp is four colours, the first at
// the start of a cycle and the last at its end, mixed in OKLab (Björn Ottosson's; the rectangular
// form of OKLCH, as Feedback and Delay carry it), so the steps between them look even. The
// built-in ones are kept as OKLab constants (STOPS; their sRGB values beside them); Custom's are
// the four colour parameters.
//
// Bands n > 0 cuts each cycle into n flat steps: the first is the ramp's first colour and the
// last its last (Spectrum, which comes round, spreads n hues evenly). At a fold the step before
// it and the step after are the same colour, one step twice as wide with no edge in it; so a
// fold has no line, and with Fold on and no bands there are no lines at all. Edges, between bands
// and where the ramp starts again, are a pixel wide whatever their slope: the place counted in
// bands, its screen-space derivative gives how far the nearest edge is in px, and the colours of
// the two sides are mixed by how much of the pixel each covers. Lines draws a line of Line colour
// along each edge from the same distance, `lines` frame heights wide, so as wide on any canvas
// (and at Half size). A flat part of the picture has no slope and gets no line, nor does an edge
// that brightness can't cross (the start of the ramp at black, its end at white) unless a field
// into Shift carries it across. The derivative is a difference between neighbouring pixels, so it
// is only a slope where the picture is smooth: a step of half a band or more in one px is a hard
// edge of the picture's own, which gets a hard change of colour and no line (STEEP), and a step
// in Shift's field that leaves the colours as they were counts as none: whole cycles, as the seam
// of an unwrapped phase makes, or with Fold pairs of them (there a seam of one cycle turns the
// ramp round, and shows).
//
// Keep brings back the picture's own brightness under the ramp's colour: the colour is scaled
// to the pixel's brightness, paled towards grey where a channel would pass what the pixel's alpha
// can hold and grey where the colour is too dark to scale. At 1 every pixel is as bright as it
// was, read as above.
//
// Alpha is kept: the ramp's colour is weighted by it, and the result is linear and premultiplied
// as every Picture wire carries it. Light brighter than 1 reads as white. Any kind reads as its
// picture. Unplugged, the output is transparent black.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform int ramp;                   // 0 spectrum, 1 fire, 2 thermal, 3 ocean, 4 neon, 5 sunset, 6 custom
uniform vec3 colour_a, colour_b, colour_c, colour_d;    // linear Rec.709 (the host decodes '#rrggbb')
uniform float cycles, shift, cycle;
uniform int fold;                   // 1: every second cycle runs backwards
uniform float bands;                // steps a cycle; 0: smooth
uniform float lines;                // frame heights; 0: none
uniform vec3 line_colour;
uniform float keep;

layout(location = 0) out vec4 picture;

const int SPECTRUM = 0, CUSTOM = 6;
const float WHITE = 0.99999;        // the most brightness reads: white ends the last cycle
const float TOO_DARK = 0.02;        // under this brightness a colour is too dark to scale up: Keep greys it
const vec2 STEEP = vec2(0.5, 1.0);  // bands a px: from the first the slope is trusted less, at the second not at all

// The built-in ramps' stops in OKLab, four each, in the order of the manifest's choices from Fire.
const vec3 STOPS[20] = vec3[20](
    // fire: #000000, #c21500, #ffb400, #ffffff
    vec3(0.0000, 0.0000, 0.0000), vec3(0.5176, 0.1753, 0.1038), vec3(0.8197, 0.0341, 0.1672), vec3(1.0000, 0.0000, 0.0000),
    // thermal: #00000a, #8c0aa5, #f58a0a, #fffff0
    vec3(0.0654, -0.0047, -0.0451), vec3(0.4697, 0.1678, -0.1428), vec3(0.7344, 0.0864, 0.1475), vec3(0.9960, -0.0057, 0.0188),
    // ocean: #00061f, #0a3f9e, #19c2c2, #eafff7
    vec3(0.1348, -0.0092, -0.0569), vec3(0.4016, -0.0245, -0.1616), vec3(0.7386, -0.1187, -0.0314), vec3(0.9825, -0.0240, 0.0038),
    // neon: #0d0221, #ff2ec4, #25e8ff, #f6ff8a
    vec3(0.1418, 0.0288, -0.0596), vec3(0.6840, 0.2582, -0.0789), vec3(0.8534, -0.1254, -0.0665), vec3(0.9693, -0.0543, 0.1303),
    // sunset: #1b0b3a, #b3125f, #ff7a1a, #ffe9a8
    vec3(0.2076, 0.0334, -0.0782), vec3(0.5025, 0.1948, 0.0006), vec3(0.7236, 0.1228, 0.1407), vec3(0.9369, -0.0023, 0.0856));

vec3 decode(vec3 c)                 // sRGB -> linear
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec3 oklab(vec3 c)                  // linear sRGB -> OKLab
{
    vec3 lms = pow(max(mat3(0.4122214708, 0.2119034982, 0.0883024619,
                            0.5363325363, 0.6806995451, 0.2817188376,
                            0.0514459929, 0.1073969566, 0.6299787005) * c, 0.0), vec3(1.0 / 3.0));
    return mat3(0.2104542553, 1.9779984951, 0.0259040371,
                0.7936177850, -2.4285922050, 0.7827717662,
                -0.0040720468, 0.4505937099, -0.8086757660) * lms;
}

vec3 linear_srgb(vec3 lab)
{
    vec3 lms = mat3(1.0, 1.0, 1.0,
                    0.3963377774, -0.1055613458, -0.0894841775,
                    0.2158037573, -0.0638541728, -1.2914855480) * lab;
    return mat3(4.0767416621, -1.2684380046, -0.0041960863,
                -3.3077115913, 2.6097574011, -0.7034186147,
                0.2309699292, -0.3413193965, 1.7076147010) * (lms * lms * lms);
}

vec3 stop(int i)                    // the ramp's stop i (0 .. 3), in OKLab
{
    if (ramp == CUSTOM) return oklab(i == 0 ? colour_a : i == 1 ? colour_b : i == 2 ? colour_c : colour_d);
    return STOPS[(clamp(ramp, 1, CUSTOM - 1) - 1) * 4 + i];
}

vec3 ramp_colour(float t)           // the ramp at t (0 its start .. 1 its end), in linear light
{
    if (ramp == SPECTRUM)
        return decode(clamp(abs(mod(6.0 * t + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0));
    float f = 3.0 * clamp(t, 0.0, 1.0);
    int i = int(min(floor(f), 2.0));
    return clamp(linear_srgb(mix(stop(i), stop(i + 1), f - float(i))), 0.0, 1.0);   // OKLab's straight line can just leave sRGB
}

bool backwards(float a_cycle)       // whether that cycle (a whole number) runs the ramp from its end
{
    return fold == 1 && a_cycle - 2.0 * floor(0.5 * a_cycle) > 0.5;
}

// The colour of the band (or, smooth, the cycle) numbered `index`, `into` of the way through it.
vec3 shade(float index, float into, float n)
{
    if (n < 1.0) return ramp_colour(backwards(index) ? 1.0 - into : into);
    float last = ramp == SPECTRUM ? n : max(n - 1.0, 1.0);      // Spectrum's end is its start again
    float in_cycle = floor(index / n), band = index - n * in_cycle;
    return ramp_colour((backwards(in_cycle) ? n - 1.0 - band : band) / last);
}

// Displayed values c at brightness y, no channel over `most` (which is at least y).
vec3 relit(vec3 c, float y, float most)
{
    float was = lumen_key_luminance(c);
    vec3 q = mix(vec3(y), c * (y / max(was, 1e-4)), clamp(was / TOO_DARK, 0.0, 1.0));
    float top = max(q.r, max(q.g, q.b));
    if (top > most) q = y + (q - y) * (most - y) / (top - y);   // towards grey y: the brightness stays
    return q;
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec4 v = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
    float y = min(lumen_key_luminance(lumen_encode_srgb(v.rgb)), WHITE);

    float n = floor(clamp(bands, 0.0, 16.0) + 0.5);
    float per = max(n, 1.0);                            // edges a cycle
    float round_again = fold == 1 ? 2.0 * per : per;    // the place's change that brings every colour back
    float start = (drive_shift(shift) + cycle - 2.0 * floor(0.5 * cycle)) * per;   // Cycle less pairs of cycles: the same either way
    float reach = cycles * per;                         // from black to white, in bands
    float place = start + reach * y;
    // how much the place changes from one pixel to the next, across and down: Shift's share less
    // what brings the colours round again (a phase's seam), brightness's as it is (it has no seams)
    vec2 shifted = vec2(dFdx(start), dFdy(start));
    shifted -= round_again * floor(shifted / round_again + 0.5);
    float slope = length(shifted + reach * vec2(dFdx(y), dFdy(y)));     // bands a px
    float sure = 1.0 - smoothstep(STEEP.x, STEEP.y, slope);     // that it is a slope, not a hard edge
    float edge = floor(place + 0.5);                    // the nearest one
    float off = place - edge;
    // An edge the place crosses near here. Brightness alone can't pass the ramp's start at black
    // or its end at white, only sit on them (a black background, the noise in a camera's darks),
    // so those two count only as far as Shift's own slope carries them within the line's reach.
    float half_width = 0.5 * lines * resolution.y;      // the line's, px
    float carried = (0.5 + half_width) * length(shifted);
    bool crossed = slope > 0.0 && edge > start - carried + 1e-4 && edge < start + reach * WHITE + carried - 1e-4;
    float above = step(0.0, off);
    if (crossed) above = mix(above, clamp(off / slope + 0.5, 0.0, 1.0), sure);
    vec3 c = mix(shade(edge - 1.0, min(off + 1.0, 1.0), n), shade(edge, max(off, 0.0), n), above);

    vec3 lit = c * v.a;
    if (keep > 0.0) {
        // premultiplied, so a channel holds the alpha's worth at most (more would add light
        // when the picture is laid over another)
        vec3 shown = lumen_encode_srgb(lit);
        float most = max(lumen_encode_srgb(vec3(v.a)).r, y);
        lit = decode(mix(shown, relit(shown, y, most), clamp(keep, 0.0, 1.0)));
    }
    bool turns = fold == 1 && edge - per * floor(edge / per) < 0.5;     // a fold: the same colour both sides, no edge
    if (lines > 0.0 && crossed && !turns) {
        float d = abs(off) / slope;                     // px to the edge
        float covered = clamp(min(d + 0.5, half_width) - max(d - 0.5, -half_width), 0.0, 1.0);
        lit = mix(lit, line_colour * v.a, covered * sure);
    }
    picture = vec4(lit, v.a);
}
