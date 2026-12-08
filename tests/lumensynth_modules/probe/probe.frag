// A test module: copies what its input reads, and says what the host told it about the wire.
// copy: the input as read. seen: R = 1 when the input is wired, G = the wire's kind (KIND_*).
uniform sampler2D in_source;
uniform int plug_source;
uniform int kind_source;

layout(location = 0) out vec4 copy;
layout(location = 1) out vec4 seen;

void main()
{
    copy = plug_source == 1 ? texelFetch(in_source, ivec2(gl_FragCoord.xy), 0) : vec4(0.0);
    seen = vec4(float(plug_source), float(kind_source), 0.0, 1.0);
}
