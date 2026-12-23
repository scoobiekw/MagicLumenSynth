// A test module: a grey whose brightness as displayed (its sRGB-encoded value) rises evenly from
// left to right, (column + 0.5) / width, so no column is quite black or white and the levels
// k / n fall between columns when the width divides by n. With `down` it rises from the top row
// to the bottom one instead. At alpha a, as a Picture wire carries it: linear light, premultiplied.
uniform float a;
uniform int down;

layout(location = 0) out vec4 picture;

void main()
{
    float level = down == 1 ? 1.0 - gl_FragCoord.y / resolution.y : gl_FragCoord.x / resolution.x;
    vec3 c = vec3(level);
    c = mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
    picture = vec4(c * a, a);
}
