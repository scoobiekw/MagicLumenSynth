// THROWAWAY (#799): the module's own pass. Full-size methods gather here; half-size ones lay their
// blur over the sharp picture, which in-focus pixels keep bit for bit (hyacinth's composite).
layout(location = 0) out vec4 picture;

void main()
{
    ivec2 i = ivec2(gl_FragCoord.xy);
    vec4 sharp = input_at(i);
    float cc = coc_of(nearness_at(i));
    if (method == 0 || method == 4) {
        iris_from_params();
        vec2 p = gl_FragCoord.xy;
        float reach = method == 0 ? max(abs(cc), abs(coc_of(1.0))) : tile_reach(p);
        Gathered g = gaffer_gather(p, restored(sharp), cc, reach, int(taps + 0.5), 0.01 * blur * resolution.y);
        float blurred = smoothstep(0.75, 1.5, abs(cc));
        picture = vec4(mix(mix(sharp.rgb, g.near, g.front), g.colour.rgb, blurred), sharp.a);
        return;
    }
    vec4 b = texture(pass_blurred, gl_FragCoord.xy / resolution);
    float own = smoothstep(0.75, 1.5, abs(cc));
    picture = vec4(mix(mix(sharp.rgb, b.rgb, b.a), b.rgb, own), sharp.a);
}
