// Delay (scoobiekw/MagicLumenSynth#257): its input from some time ago. It keeps what it records,
// the `record` output, as a history (manifest "history", max_length frames long) and shows it
// `delay` back:
//   record  = the input, or with Regeneration the brighter of the input and the delayed picture
//             faded by it, so an echo comes round again a delay later (beyond max_length)
//   picture = record, age frames ago: age = delay x delay_frames_per_unit (the service's, for
//             beats, seconds or frames), read per pixel when a wire drives the delay
// Ages under 1 blend the input now with the last frame recorded, so the delay sweeps down to 0
// with no step; a fractional age blends the frames either side (history_record's), and an age
// past what is held reads the oldest frame held, so a sweep never shows black.
//
// RGB mode takes each channel from its own age: out of premultiplied form, the largest of the
// three alphas, and premultiplied again by it. A sample with no alpha (light added, not covered)
// keeps its channel as it is.
//
// Frozen (the Freeze Trigger, delay_frozen), the host writes nothing into the history (the
// service holds it: services.py), so the delay scrubs back through the frames held: age 0 and 1
// are then the last one held. An empty history shows the input.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int mode;                   // 0 all, 1 rgb
uniform float delay, delay_red, delay_green, delay_blue;
uniform float regeneration;
uniform float delay_frames_per_unit;
uniform int delay_frozen;

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 record;

const float LIMIT = 1024.0;         // the most a channel holds in the record

vec4 safe(vec4 v)
{
    if (any(isnan(v)) || any(isinf(v)) || any(notEqual(v, v))) return vec4(0.0);     // v != v: NaN where isnan is folded away
    return vec4(clamp(v.rgb, -LIMIT, LIMIT), clamp(v.a, 0.0, 1.0));
}

// The picture `d` units of delay ago at this pixel; `now` is the input now.
vec4 delayed(float d, vec4 now)
{
    float age = max(d * delay_frames_per_unit, 0.0);
    if (delay_frozen == 1) age = max(age, 1.0);
    age = min(age, float(history_record_count));
    if (age <= 0.0) return now;
    if (age < 1.0) return mix(now, history_record(1.0), age);
    return history_record(age);
}

float channel(vec4 v, int c, float alpha)
{
    return v.a > 1e-4 ? v[c] / v.a * alpha : v[c];
}

void main()
{
    vec4 now = plug_picture == 1
        ? safe(lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture)) : vec4(0.0);
    vec4 shown;
    if (mode == 0) {
        shown = delayed(drive_delay(delay), now);
    } else {
        vec4 r = delayed(drive_delay_red(delay_red), now);
        vec4 g = delayed(drive_delay_green(delay_green), now);
        vec4 b = delayed(drive_delay_blue(delay_blue), now);
        float a = max(max(r.a, g.a), b.a);
        shown = vec4(channel(r, 0, a), channel(g, 1, a), channel(b, 2, a), a);
    }
    picture = safe(shown);
    record = safe(max(now, picture * clamp(regeneration, 0.0, 1.0)));
}
