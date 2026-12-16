// Drop shadow's Blur, across (DropShadow.glsl): the shape (Spread's, or the alpha) blurred along x.
layout(location = 0) out vec4 blurred_across;

void main()
{
    vec2 dir = vec2(1.0, 0.0);
    float a = spread > 0.0 ? linear_gauss(pass_spread_y, gl_FragCoord.xy, dir, blur_sigma(), blur_reach()).r
                           : linear_gauss(pass_shape, gl_FragCoord.xy, dir, blur_sigma(), blur_reach()).r;
    blurred_across = vec4(a, 0.0, 0.0, 1.0);
}
