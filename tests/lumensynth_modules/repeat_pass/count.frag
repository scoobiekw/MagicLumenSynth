// Each run: one more (r), the run's index (g), the runs in all (b), the sum of the indices (a).
layout(location = 0) out vec4 n;

void main()
{
    vec4 was = texelFetch(pass_n, ivec2(gl_FragCoord.xy), 0);
    n = vec4(was.r + 1.0, float(pass_index), float(pass_count), was.a + float(pass_index));
}
