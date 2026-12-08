// A test module: a uniform grey Picture, `level` of linear light (straight) at `coverage`,
// premultiplied as every Picture wire is.
uniform float level;
uniform float coverage;

layout(location = 0) out vec4 picture;

void main()
{
    picture = vec4(vec3(level * coverage), coverage);
}
