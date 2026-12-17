// OMT In: an Open Media Transport source on the network (#610). `source` names it ("any": the
// first found; part of a name finds it too, "Camera" finds "STAGE-PC (Camera)"); bandwidth lowest
// asks for the source's preview, an eighth of its size.
uniform int alpha;

layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(alpha == 1);
}
