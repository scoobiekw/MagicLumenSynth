// A test module: an opaque grey Picture whose level is an even ramp over pixel indices (column x
// from the left, row y from the top): rise_x * x + rise_y * y, so its slope is the same
// everywhere. Levels pass 1 and, with a negative rise, go below 0: a wire carries both.
uniform float rise_x;
uniform float rise_y;

layout(location = 0) out vec4 picture;

void main()
{
    float x = floor(gl_FragCoord.x);
    float y = floor(resolution.y - gl_FragCoord.y);
    picture = vec4(vec3(rise_x * x + rise_y * y), 1.0);
}
