// Blur, down at quarter size (Blur.glsl; Amount above QUARTER_ABOVE only; read only
// once quartered()).
layout(location = 0) out vec4 quarter_blurred;

void main()
{
    quarter_blurred = linear_gauss(pass_quarter_across, quarter_size(), gl_FragCoord.xy, vec2(0.0, 1.0), 0.25 * sigma_px());
}
