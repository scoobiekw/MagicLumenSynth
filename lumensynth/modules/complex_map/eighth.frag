// Complex map's picture at an eighth of its size, made from the half-size one (half.frag): a pixel
// here is 4 x 4 of its, taken in four reads, each between four.
layout(location = 0) out vec4 smallest;

void main()
{
    vec2 size = vec2(textureSize(pass_half, 0)), at = 4.0 * floor(gl_FragCoord.xy);
    vec4 sum = vec4(0.0);
    for (int j = 0; j < 2; j++)
        for (int i = 0; i < 2; i++)
            sum += texture(pass_half, (at + 1.0 + 2.0 * vec2(i, j)) / size);
    smallest = 0.25 * sum;
}
