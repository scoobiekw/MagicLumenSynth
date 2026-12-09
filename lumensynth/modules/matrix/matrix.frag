// The Matrix router: one output port's selected input, as a hard cut (it never fades). Its
// pass runs once per output port (a per-port pass); the host's matrix service (services.py)
// binds the input that port's output<n> selects. Nothing selected, an unwired input or one
// past the last is transparent black. Any kind reads as its picture.
uniform sampler2D source;
uniform int source_plug;
uniform int source_kind;

layout(location = 0) out vec4 picture;

void main()
{
    picture = source_plug == 0 ? vec4(0.0)
                               : lumen_picture(texelFetch(source, ivec2(gl_FragCoord.xy), 0), source_kind);
}
