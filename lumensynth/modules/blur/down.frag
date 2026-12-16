// Blur: the picture at half size (Blur.glsl), each texel the mean of the four it covers; a
// texel past the canvas's edge (an odd size) reads the edge's.
layout(location = 0) out vec4 halved;

vec4 texel(ivec2 i)
{
    i = clamp(i, ivec2(0), ivec2(resolution) - 1);
    return lumen_picture(texelFetch(in_picture, i, 0), kind_picture);
}

void main()
{
    if (plug_picture == 0) { halved = vec4(0.0); return; }
    ivec2 i = 2 * ivec2(gl_FragCoord.xy);
    halved = 0.25 * (texel(i) + texel(i + ivec2(1, 0)) + texel(i + ivec2(0, 1)) + texel(i + ivec2(1, 1)));
}
