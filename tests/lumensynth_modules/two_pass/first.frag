// The first pass: the input plus `add`, into the target `half`.
uniform sampler2D in_source;
uniform int plug_source;
uniform float add;

layout(location = 0) out vec4 half_;

void main()
{
    vec4 v = plug_source == 1 ? texelFetch(in_source, ivec2(gl_FragCoord.xy), 0) : vec4(0.0);
    half_ = v + vec4(add);
}
