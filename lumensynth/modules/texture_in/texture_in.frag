// Texture In: a picture another app shares on this computer, over Spout on Windows and Syphon on
// macOS (the host's video system, as Video Out sends over). `source` names the sender ("any":
// Spout's active sender, Syphon's first server); `alpha` off makes it opaque.
uniform int alpha;

layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(alpha == 1);
}
