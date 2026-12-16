// Drop shadow's shape (DropShadow.glsl): the picture's alpha moved by the offset's whole pixels
// (r) and its coverage (g: 1 from an alpha of 1/255 up, less below).
layout(location = 0) out vec4 shape;

void main()
{
    float a = input_alpha(ivec2(gl_FragCoord.xy) - whole_shift());
    shape = vec4(a, min(a * 255.0, 1.0), 0.0, 1.0);
}
