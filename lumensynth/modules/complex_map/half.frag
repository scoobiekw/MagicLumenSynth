// Complex map's picture at half size, each pixel the mean of its 2 x 2: what complex_map.frag
// reads where the map shrinks the picture.
uniform sampler2D in_picture;
uniform int kind_picture;

layout(location = 0) out vec4 smaller;

void main()
{
    ivec2 last = textureSize(in_picture, 0) - 1, at = 2 * ivec2(gl_FragCoord.xy);
    vec4 sum = vec4(0.0);
    for (int j = 0; j < 2; j++)
        for (int i = 0; i < 2; i++)
            sum += lumen_picture(texelFetch(in_picture, min(at + ivec2(i, j), last), 0), kind_picture);
    smaller = 0.25 * sum;
}
