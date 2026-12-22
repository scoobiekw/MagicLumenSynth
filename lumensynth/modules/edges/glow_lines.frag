// Edges' Glow, first pass, at half size: the lines in their colour (premultiplied; alpha the line), each
// texel the mean of the four canvas px it covers, each exactly edges.frag's, for glow_x.frag and
// glow_y.frag to blur.
layout(location = 0) out vec4 coloured;

void main()
{
    vec4 sum = vec4(0.0);
    for (int k = 0; k < 4; k++) {
        vec2 p = 2.0 * floor(gl_FragCoord.xy) + vec2(float(k & 1), float(k >> 1)) + 0.5;
        if (any(greaterThanEqual(p, resolution))) p = min(p, resolution - 0.5);     // an odd size's last texel
        vec2 gradient;
        float line, response;
        found_line(p, line, gradient, response);
        sum += vec4(line_colour(p, gradient) * line, line);
    }
    coloured = 0.25 * sum;
}
