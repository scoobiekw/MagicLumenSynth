// The Router: the selected inputs' pictures on the Program and Preview buses, as a hard cut
// (it never fades). The host's router service (services.py) binds the inputs that `program`
// and `preview` select; an empty one is transparent black. Any kind reads as its picture.
uniform sampler2D bus_program;
uniform int bus_program_plug;
uniform int bus_program_kind;
uniform sampler2D bus_preview;
uniform int bus_preview_plug;
uniform int bus_preview_kind;

layout(location = 0) out vec4 program_bus;     // not "program": that is the parameter
layout(location = 1) out vec4 preview_bus;

vec4 bus(sampler2D s, int plug, int kind)
{
    if (plug == 0) return vec4(0.0);
    return lumen_picture(texelFetch(s, ivec2(gl_FragCoord.xy), 0), kind);
}

void main()
{
    program_bus = bus(bus_program, bus_program_plug, bus_program_kind);
    preview_bus = bus(bus_preview, bus_preview_plug, bus_preview_kind);
}
