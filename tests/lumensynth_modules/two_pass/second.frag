// The module's own pass: twice what the first drew.
layout(location = 0) out vec4 out_;

void main()
{
    out_ = 2.0 * texelFetch(pass_half, ivec2(gl_FragCoord.xy), 0);
}
