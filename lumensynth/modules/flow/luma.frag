// Flow's memory of one frame: the blurred brightness now (r) beside what it was on the Flow's last
// run (g: this target's own r, which a pass reads as its last run left it and the host keeps
// between frames), and whether there was a last run (b), so nothing is measured against the black
// of a target just made (the first frame, a switch of Half size).
layout(location = 0) out vec4 luma;

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    vec4 last = texelFetch(pass_luma, i, 0);
    luma = vec4(texelFetch(pass_brightness, i, 0).r, last.r, last.a, 1.0);
}
