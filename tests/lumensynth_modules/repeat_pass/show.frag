layout(location = 0) out vec4 out_;

void main()
{
    out_ = texelFetch(pass_n, ivec2(gl_FragCoord.xy), 0);
}
