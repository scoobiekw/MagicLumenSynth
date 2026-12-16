// Blur, quarter size (Blur.glsl): the half-size picture halved again, by one bilinear read at the
// corner its four texels share (their mean).
layout(location = 0) out vec4 quartered_picture;

void main()
{
    quartered_picture = texture(pass_half, 2.0 * gl_FragCoord.xy / half_size());
}
