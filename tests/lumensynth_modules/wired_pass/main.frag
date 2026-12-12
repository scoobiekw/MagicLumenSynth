layout(location = 0) out vec4 out_;
layout(location = 1) out vec4 extra;

void main()
{
    out_ = vec4(0.5);
    extra = texelFetch(pass_costly, ivec2(gl_FragCoord.xy), 0);
}
