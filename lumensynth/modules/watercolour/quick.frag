// Watercolour's Quick wash (Watercolour.glsl): the half-size picture pulled toward washes of even
// colour, in 13 reads. Each pixel looks at itself, six neighbours half a Brush away and six a
// whole Brush away (two rings, the outer turned 30 degrees, so they cover a disc), and:
//   1. blurs: the mean of itself and the near ring, which noise and fine texture don't survive;
//   2. snaps: the mean of all 13, each weighed by how near its colour is to that blur
//      (exp(-distance^2 / 2 SNAP^2), on sRGB-encoded values and alpha, as the eye weighs
//      differences): the colour of the side of an edge most of its neighbourhood is on. It goes
//      PULL times as far from the blur as that mean is, so a soft change of colour steepens into
//      the edge between two washes, but never past the darkest and lightest of what it read.
// Where its neighbours agree (a flat colour, an even ramp) there is nowhere to go and the pixel
// keeps its colour. A draft of the Painted wash: it follows no edge flow, and a large Brush
// reads sparsely. Means are of linear premultiplied light, so light over 1 comes through.
layout(location = 0) out vec4 washed;

const float SNAP = 0.1;             // how far apart in colour (encoded, 0..1) still counts as the same wash
const float PULL = 2.0;             // how far past the snapped mean a pixel goes: 1 would only smooth
const float FLOOR = 1e-6;           // a weight's least, so a pixel between two far colours still has a mean
const vec2 RING[6] = vec2[6](vec2(1.0, 0.0), vec2(0.5, 0.8660254), vec2(-0.5, 0.8660254),      // 60 degrees apart
                            vec2(-1.0, 0.0), vec2(-0.5, -0.8660254), vec2(0.5, -0.8660254));

vec4 seen(vec4 v)                   // what colours are compared on
{
    return vec4(lumen_encode_srgb(v.rgb), v.a);
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    float r = brush_px();
    vec4 taps[13];
    taps[0] = small_at(p);
    for (int k = 0; k < 6; k++) {
        taps[1 + k] = small_at(p + 0.5 * r * RING[k]);
        taps[7 + k] = small_at(p + r * RING[k].yx);                     // the same ring, turned 30 degrees
    }
    vec4 blur = vec4(0.0);
    for (int k = 0; k < 7; k++) blur += taps[k];
    blur /= 7.0;
    vec4 key = seen(blur), sum = vec4(0.0), lo = taps[0], hi = taps[0];
    float weights = 0.0;
    for (int k = 0; k < 13; k++) {
        vec4 d = seen(taps[k]) - key;
        float w = exp(-0.5 * dot(d, d) / (SNAP * SNAP)) + FLOOR;
        sum += w * taps[k];
        weights += w;
        lo = min(lo, taps[k]);
        hi = max(hi, taps[k]);
    }
    washed = clamp(blur + PULL * (sum / weights - blur), lo, hi);
}
