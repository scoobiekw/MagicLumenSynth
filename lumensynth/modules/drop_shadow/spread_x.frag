// Drop shadow's Spread, across (DropShadow.glsl): the shape's alpha (r) and coverage (g) blurred
// along x.
layout(location = 0) out vec4 spread_across;

void main()
{
    spread_across = vec4(linear_gauss(pass_shape, gl_FragCoord.xy, vec2(1.0, 0.0), spread_sigma(), spread_reach()),
                         0.0, 1.0);
}
