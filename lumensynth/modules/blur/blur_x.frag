// Blur, across at half size (Blur.glsl); nothing while it blurs at quarter size.
layout(location = 0) out vec4 across;

void main()
{
    if (quartered()) { across = vec4(0.0); return; }
    across = linear_gauss(pass_half, half_size(), gl_FragCoord.xy, vec2(1.0, 0.0), 0.5 * sigma_px());
}
