// Edges' lines, found once a frame (EdgesLines.glsl): the gradient toward the light (xy), the response
// after Steady (z) and how much line there is (w). found_line() (EdgesFound.glsl) reads it.
layout(location = 0) out vec4 found;

void main()
{
    vec2 gradient;
    float line, response;
    edge_line(gl_FragCoord.xy, line, gradient, response);
    found = vec4(gradient, response, line);
}
