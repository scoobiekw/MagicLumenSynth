// A test module: its input as read (nothing when unwired) plus `add` in every channel. Wired
// into a feedback loop, it counts frames.
uniform sampler2D in_source;
uniform int plug_source;
uniform float add;

layout(location = 0) out vec4 sum;

void main()
{
    vec4 v = plug_source == 1 ? texelFetch(in_source, ivec2(gl_FragCoord.xy), 0) : vec4(0.0);
    sum = v + vec4(add);
}
