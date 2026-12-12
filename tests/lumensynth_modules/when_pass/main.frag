layout(location = 0) out vec4 out_;

void main()
{
    out_ = texelFetch(pass_costly, ivec2(gl_FragCoord.xy), 0);
}
