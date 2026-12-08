// A test module: writes its parameters out as the shader sees them, so tests can read them.
// values: R = level (field-driven, through drive_level), G = gain, B = mode (choice index), A = on.
// more: R = speed's accumulated position, G = how many times fire was triggered.
uniform float level;
uniform float gain;
uniform int mode;
uniform int on;
uniform float speed;
uniform int fire;

layout(location = 0) out vec4 values;
layout(location = 1) out vec4 more;

void main()
{
    values = vec4(drive_level(level), gain, float(mode), float(on));
    more = vec4(speed, float(fire), 0.0, 1.0);
}
