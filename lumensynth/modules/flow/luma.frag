// Flow's memory of one frame, at each small texel: the blurred brightness now (r) beside what it
// was before it last changed (g), the seconds between the two (b; 0 while there is nothing to
// measure) and 1 + the seconds since it last changed (a; 0 in a target just made). It reads this
// target's own texel, which a pass reads as its last run left it and the host keeps between
// frames.
//   changed       now moves to before, over the seconds since it was taken: the Flow's own frames
//                 or, from a source slower than the canvas (a 30 frames a second camera on a 60
//                 frames a second canvas), the source's
//   unchanged     for up to HELD seconds it is taken for a source's frame shown again (or the
//                 Flow run again in one frame), and what was measured stands; longer, for a
//                 still picture: nothing to measure, and a change after it is a frame's
//   no memory     a target just made (the first frame, a switch of Half size) or a step of STALL
//                 or longer (an idle Flow starting again, a stalled frame): it starts again from
//                 this frame, so nothing is measured against black or against another moment
// A camera's noise changes every texel on every new frame, so only a source with none (a
// generator, a paused Media) waits HELD seconds to read as still.
layout(location = 0) out vec4 luma;

const float HELD = 0.1;             // seconds: sources down to 10 frames a second are followed frame by frame

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    vec4 last = texelFetch(pass_luma, i, 0);
    float fresh = texelFetch(pass_brightness, i, 0).r;
    float age = last.a - 1.0 + frame_dt;                    // seconds since `now` was taken
    if (last.a < 0.5 || frame_dt >= STALL) luma = vec4(fresh, fresh, 0.0, 1.0);
    else if (fresh != last.r) luma = vec4(fresh, last.r, age, 1.0);
    else if (last.b > 0.0 && age <= HELD) luma = vec4(last.rgb, 1.0 + age);
    else luma = vec4(last.r, last.r, 0.0, 1.0);
}
