// A test module: phase ramps in cycles over pixel indices (column x from the left, row y from
// the top). R = freq_x * x, plus `seam` whole cycles from just right of the middle column on (an
// unwrapped phase's seam, as atan-based patterns have; inside a 2x2 pixel quad, where a
// derivative sees it); G = freq_y * y; B = amplitude; A = coverage.
// Both outputs carry the same values: `phase` is one phase (no pair flag), `pair` a pair.
uniform float freq_x;
uniform float freq_y;
uniform float seam;
uniform float amplitude;
uniform float coverage;

layout(location = 0) out vec4 phase;
layout(location = 1) out vec4 pair;

void main()
{
    float x = floor(gl_FragCoord.x);
    float y = floor(resolution.y - gl_FragCoord.y);
    float r = freq_x * x + (x > floor(resolution.x * 0.5) ? seam : 0.0);
    phase = vec4(r, freq_y * y, amplitude, coverage);
    pair = phase;
}
