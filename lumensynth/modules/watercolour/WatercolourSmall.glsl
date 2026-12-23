// Watercolour: the half-size picture (small.frag's) read between its pixels, which is what both
// washes work on. For every wash pass, never small.frag itself, which draws it.
vec4 small_at(vec2 q)               // q in the washes' px, as gl_FragCoord; linear, premultiplied
{
    return texture(pass_small, q / wash_size());
}

vec4 paint_source(vec2 q)           // what LumenPaint.glsl paints, and finds the edge flow of
{
    return small_at(q);
}
