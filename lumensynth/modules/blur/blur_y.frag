// Blur, down at half size (Blur.glsl): what blur_x drew, blurred along y; nothing while it blurs
// at quarter size.
layout(location = 0) out vec4 blurred;

void main()
{
    if (quartered()) { blurred = vec4(0.0); return; }
    blurred = linear_gauss(pass_across, half_size(), gl_FragCoord.xy, vec2(0.0, 1.0), 0.5 * sigma_px());
}
