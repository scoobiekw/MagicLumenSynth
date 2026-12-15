// Solid: one colour at an opacity over the whole canvas (#140). Wired as A of an alpha Mixer, with
// a picture as its B, it is a background under that picture: Magic Moire Studio's, laid under the
// finished blend source-over in every mode (blend.blend_np), as patches/magic_moire_studio.json does.
uniform vec3 color;         // linear
uniform float opacity;

layout(location = 0) out vec4 picture;      // linear, premultiplied

void main()
{
    picture = vec4(color * opacity, opacity);
}
