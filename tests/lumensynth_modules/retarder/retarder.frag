// A test module: a uniform Polarization wire, `waves` of retardance with its fast axis at `axis`
// turns, at `coverage`.
uniform float waves;
uniform float axis;
uniform float coverage;

layout(location = 0) out vec4 polarization;

void main()
{
    polarization = vec4(waves, axis, 0.0, coverage);
}
