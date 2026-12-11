// A test module: writes its weighed parameters out as the shader sees them, so tests can read
// them. values: R = x, G = zoom, B = loose (not weighed). The shader never sees weight.
uniform float x;
uniform float zoom;
uniform float loose;

layout(location = 0) out vec4 values;

void main()
{
    values = vec4(x, zoom, loose, 1.0);
}
