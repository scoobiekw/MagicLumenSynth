// NDI In: an NDI source on the network, full NDI or NDI|HX (the NDI SDK decodes HX). `source`
// names it ("any": the first found; part of a name finds it too, "Camera" finds
// "STAGE-PC (Camera)"); bandwidth lowest asks for the source's small preview stream.
uniform int alpha;

layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(alpha == 1);
}
