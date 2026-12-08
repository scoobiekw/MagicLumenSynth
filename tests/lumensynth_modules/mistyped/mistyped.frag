// A test module that compiles but can't run: its float parameter `level` is declared as a
// vec3, so the host can't set it when it runs the pass.
uniform vec3 level;

layout(location = 0) out vec4 picture;

void main()
{
    picture = vec4(level, 1.0);
}
