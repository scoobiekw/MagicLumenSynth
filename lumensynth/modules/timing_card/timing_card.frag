// Timing card: when this frame was drawn, shown as a place, to line the projected picture up with
// the tempo source and read the Lag compensation off it (scoobiekw/MagicLumenSynth#943).
//
// `beat` is the picture beat, the Lag compensation ahead of the counted one (clock.py). What is on
// the wall was drawn some delay ago, so at the instant a beat falls for the music the card reads the
// amount set minus that delay: a needle at -120 ms means add 120 ms.
//
// The needle's place is the beat's distance from the nearest whole beat (-0.5 to 0.5) across the
// ruler, so it crosses 0, in the middle, as the beat falls, and jumps back to the left half way
// between two. A tick every 50 ms (long every 100) is worked out from the tempo; 0 also has a
// triangle under the ruler, so the needle is the only thing standing above the ticks. Above, a box
// for each beat of the bar, the lit one the beat the needle is measuring from: so while the picture
// is less than half a beat out, the box is the beat that just fell. Black and white, opaque.
//
// The beat is a 32-bit float here, about a millisecond coarse after some hours' running, finer
// than the 4 ms of a phone's 240 frames a second.

layout(location = 0) out vec4 picture;

const float LEFT = 0.05;        // the ruler, as shares of the width: 0 is in the middle of it
const float WIDE = 0.9;

// Whether `x` is within a line `half_share` of the width either side of `at` (all in px), never so
// thin that no pixel's centre is in it.
bool line(float x, float at, float half_share)
{
    return abs(x - at) < max(half_share * resolution.x, 1.0);
}

void main()
{
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);     // px from the top left
    float x = p.x / resolution.x;
    float y = p.y / resolution.y;
    bool lit = false;

    // the needle
    float phase = beat - floor(beat + 0.5);
    if (y >= 0.32 && y < 0.76 && line(p.x, (LEFT + (0.5 + phase) * WIDE) * resolution.x, 0.008)) lit = true;

    // the triangle under 0, its point up at the ruler
    if (y >= 0.78 && y < 0.94 && line(p.x, (LEFT + 0.5 * WIDE) * resolution.x, 0.035 * (y - 0.78) / 0.16)) lit = true;

    // the ruler's line, and the tick nearest this pixel
    if (y >= 0.74 && y < 0.76 && x >= LEFT && x < LEFT + WIDE) lit = true;
    float beat_ms = 60000.0 / bpm;
    int k = int(floor((x - LEFT - 0.5 * WIDE) / WIDE * beat_ms / 50.0 + 0.5));
    float at_ms = float(k) * 50.0;
    if (abs(at_ms) <= 0.5 * beat_ms + 1.0) {                          // within half a beat (+1 ms: a tempo's wobble)
        float at = (LEFT + (0.5 + at_ms / beat_ms) * WIDE) * resolution.x;
        int step = k < 0 ? -k : k;
        if (y >= (step % 2 == 0 ? 0.54 : 0.65) && y < 0.76 && line(p.x, at, k == 0 ? 0.005 : 0.003)) lit = true;
    }

    // a box for each beat of the bar
    if (y >= 0.06 && y < 0.26) {
        float slot = WIDE * resolution.x / float(beats_per_bar);      // px
        float across = (p.x - LEFT * resolution.x) / slot;            // which box, and how far into its slot
        int box = int(floor(across));
        float in_slot = fract(across);
        if (box >= 0 && box < beats_per_bar && in_slot >= 0.1 && in_slot < 0.9) {
            int n = int(floor(beat + 0.5));
            int now = n >= 0 ? n % beats_per_bar : (beats_per_bar - (-n) % beats_per_bar) % beats_per_bar;
            float edge = max(0.012 * resolution.y, 1.0);              // the frame's thickness, px
            float inside = min(min((in_slot - 0.1) * slot, (0.9 - in_slot) * slot),
                               min(p.y - 0.06 * resolution.y, 0.26 * resolution.y - p.y));
            if (box == now || inside < edge) lit = true;
        }
    }

    picture = vec4(vec3(lit ? 1.0 : 0.0), 1.0);
}
