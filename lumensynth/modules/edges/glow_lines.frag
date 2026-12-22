// Edges' Glow, first pass: the lines in their colour (premultiplied; alpha the line), exactly edges.frag's,
// for glow_x.frag and glow_y.frag to blur.
layout(location = 0) out vec4 coloured;

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec2 gradient;
    float line, response;
    found_line(p, line, gradient, response);
    coloured = vec4(line_colour(p, gradient) * line, line);
}
