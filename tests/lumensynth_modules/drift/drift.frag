// A test module: a uniform Coordinates wire, the same `x` and `y` at every pixel, at `coverage`:
// a motion that is the same everywhere, as a Flow would send for a picture sliding whole.
uniform float x;
uniform float y;
uniform float coverage;

layout(location = 0) out vec4 coordinates;

void main()
{
    coordinates = vec4(x, y, 0.0, coverage);
}
