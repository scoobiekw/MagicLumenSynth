// A test module with a growing row of outputs: each output port is a uniform grey, its own
// per-port parameter `level` (out<n> shows level<n> / 8), opaque. Its pass runs once per port.
uniform int port_index;
uniform float port_level;

layout(location = 0) out vec4 picture;

void main()
{
    picture = vec4(vec3(port_level / 8.0), 1.0);
}
