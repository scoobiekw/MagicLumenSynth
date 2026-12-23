// What the Flow's passes share (scoobiekw/MagicLumenSynth#874): its uniforms, the sizes of its
// small targets, and the slope and change of the picture's brightness that its flow is solved from.
//
// The method is the gradient one (Lucas and Kanade's; the ISF pack's Optical Flow Generator, "a
// port of Andrew Bensons HS Flow", uses its one-pixel form): where the picture moves by v, its
// brightness at a place changes by -slope . v, so every place gives one equation for v, along its
// own slope. Over a window those add up to
//     (sum of slope slope^T + NOISE^2) v = -sum of slope x change
// which has both of v's parts where the window holds slopes two ways, and the part across the
// edge where it holds one (an edge can't say how it moves along itself). brightness.frag and
// luma.frag make the brightness, tensor.frag and change.frag the two sums' terms, the window
// passes add them up across the frame, motion.frag solves and eases over time, and flow.frag
// sends it out.
//
// Lengths here are in small texels (a quarter of the canvas's size, rounded up), +y up as GL has
// it; flow.frag turns the answer into frame heights a second, +y down.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int view;                   // 0 input, 1 flow
uniform float gain, noise_floor, smoothing, steady;
uniform float frame_dt;             // seconds since the Flow's last frame (the frame_step service)

const float MOST_TAU = 0.2;         // seconds: Steady's time constant at 1
const float STALL = 0.25;           // seconds: FrameStepService.MOST_DT, what frame_dt reads after an idle or a stall
const float NOISE = 0.005;          // brightness a small texel: the slope camera noise gives, which no flow is read from
const float REACH = 4.0;            // small texels a frame: no further can slopes this wide say where the picture went
const int MARGIN = 3;               // small texels: as far in from the frame's edge as the blur mixes in what is outside it

vec2 small_size() { return ceil(resolution / 4.0); }       // brightness, luma, tensor and change
vec2 window_size() { return ceil(resolution / 8.0); }      // the two windows and the motion

// The luma target at small texel i: brightness now (r), a frame before (g), whether there was one (b).
vec4 luma_at(ivec2 i)
{
    return texelFetch(pass_luma, clamp(i, ivec2(0), ivec2(small_size()) - 1), 0);
}

// Whether this run has a change to measure: a frame before (luma's b, the same all over), a step
// on from it, and not one so long (an idle Flow starting again, a stalled frame) that the frame
// before is of another moment.
bool measured()
{
    return luma_at(ivec2(0)).b > 0.5 && frame_dt > 0.0 && frame_dt < STALL;
}

// Whether small texel i counts in the sums. Near the frame's edge the blur reads the edge's own
// pixels again for what is outside, which doesn't move as the picture does, so those texels would
// read a motion of their own: they count for nothing, and the window gives them their neighbours'.
// (A target too small to spare them keeps a narrower margin.)
bool counted(ivec2 i)
{
    ivec2 size = ivec2(small_size()), margin = min(ivec2(MARGIN), (size - 1) / 4);
    return all(greaterThanEqual(i, margin)) && all(lessThan(i, size - margin));
}

// The brightness's slope at small texel i, a texel: of the mean of now and the frame before, so
// it is taken at the moment half way between them, as the change is. Between the texels either
// side, or at the frame's edge between the texel and its one neighbour.
vec2 slope_at(ivec2 i)
{
    ivec2 last = ivec2(small_size()) - 1, low = max(i - 1, ivec2(0)), high = min(i + 1, last);
    vec4 l = luma_at(ivec2(low.x, i.y)), r = luma_at(ivec2(high.x, i.y));
    vec4 d = luma_at(ivec2(i.x, low.y)), u = luma_at(ivec2(i.x, high.y));
    return 0.5 * vec2((r.r + r.g) - (l.r + l.g), (u.r + u.g) - (d.r + d.g)) / vec2(max(high - low, ivec2(1)));
}

// The brightness's change at small texel i, a second, where the slope there is `slope`. A change
// that would take the picture further than REACH (a cut, a strobe, a light coming on) is cut to
// that, so what isn't motion can't read as a great speed.
float change_at(ivec2 i, vec2 slope)
{
    vec4 here = luma_at(i);
    float most = REACH * (length(slope) + NOISE);
    return clamp(here.r - here.g, -most, most) / frame_dt;
}
