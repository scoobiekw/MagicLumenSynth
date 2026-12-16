// Blur, across at quarter size (Blur.glsl; Amount above QUARTER_ABOVE only; read only
// once quartered()).
layout(location = 0) out vec4 quarter_across;

void main()
{
    quarter_across = linear_gauss(pass_quarter, quarter_size(), gl_FragCoord.xy, vec2(1.0, 0.0), 0.25 * sigma_px());
}
