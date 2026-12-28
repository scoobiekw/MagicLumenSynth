// THROWAWAY (#799): the half-size gather. rgb: what the composite lays over a sharp pixel is the
// near layer alone, over a blurred one the whole gather; a: the near layer's coverage.
layout(location = 0) out vec4 o_blurred;

void main()
{
    iris_from_params();
    vec2 p = gl_FragCoord.xy;
    vec4 centre = texture(pass_pre2, p / vec2(textureSize(pass_pre2, 0)));
    float cc = tap_coc(p);
    int n = int(taps + 0.5);
    float margin = 0.01 * 0.5 * blur * resolution.y;
    float near = abs(0.5 * coc_of(1.0));
    Gathered g;
    if (method == 1) g = gaffer_gather(p, centre, cc, near, n, margin);
    else if (method == 2) g = hyacinth_gather(p, centre, cc, tile_reach(p), n);
    else g = gaffer_gather(p, centre, cc, tile_reach(p), n, margin);
    float own = smoothstep(0.375, 0.75, abs(cc));      // 0.75 .. 1.5 canvas px
    o_blurred = vec4(mix(g.near, g.colour.rgb, own), g.front);
}
