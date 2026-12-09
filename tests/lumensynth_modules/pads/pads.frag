// A test module with Triggers: writes how many times each has fired, as the shader sees it.
// fired: R = go (quantized by the quantize choice), G = now (immediate), B = bar (next bar).
uniform int go;
uniform int now;
uniform int bar;

layout(location = 0) out vec4 fired;

void main()
{
    fired = vec4(float(go), float(now), float(bar), 1.0);
}
