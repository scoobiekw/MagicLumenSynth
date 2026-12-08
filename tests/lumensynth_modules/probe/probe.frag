// A test module: copies what its input reads, and says what the host told it about the wire.
// copy: the input as read. seen: R = 1 when the input is wired, G = the wire's kind (KIND_*),
// B = 1 when the wire carries a phase pair. picture: the wire's standard picture reading;
// scalar: its standard scalar reading in R, G and B.
uniform sampler2D in_source;
uniform int plug_source;
uniform int kind_source;
uniform int pair_source;

layout(location = 0) out vec4 copy;
layout(location = 1) out vec4 seen;
layout(location = 2) out vec4 picture;
layout(location = 3) out vec4 scalar;

void main()
{
    vec4 v = plug_source == 1 ? texelFetch(in_source, ivec2(gl_FragCoord.xy), 0) : vec4(0.0);
    copy = v;
    seen = vec4(float(plug_source), float(kind_source), float(pair_source), 1.0);
    picture = plug_source == 1 ? lumen_picture(v, kind_source) : vec4(0.0);
    scalar = vec4(vec3(plug_source == 1 ? lumen_scalar(v, kind_source) : 0.0), 1.0);
}
