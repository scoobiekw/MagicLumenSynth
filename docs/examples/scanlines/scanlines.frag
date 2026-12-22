// Scanlines: darkens the picture in evenly spaced soft lines, as an old video monitor shows it.
//
// Places are in frame heights from the frame's centre, +x right, +y down (CODING_STANDARDS.md's
// shared contract), so the lines look the same at any canvas size. Across the lines the light goes
//   1 - Darkness x (1 - cos(2 pi phase)) / 2
// with phase counting lines: brightest at the frame's centre, darkest half a line from it. Angle
// turns the lines clockwise. Roll is a rate: `roll` is how many lines they have moved so far.
// The picture's light is scaled and its alpha kept, so a transparent picture stays as transparent.
// Any kind reads as its picture. Unplugged, the output is transparent black.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform float darkness, count, angle, roll;

layout(location = 0) out vec4 picture;

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec4 source = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);

    // this pixel, from the centre, in frame heights (GL's y runs up: turned over here)
    vec2 p = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - 0.5 * resolution) / resolution.y;

    float a = radians(angle);
    vec2 across = vec2(-sin(a), cos(a));                // 0: straight down; clockwise on screen
    float phase = dot(p, across) * count - fract(roll);
    float dark = clamp(drive_darkness(darkness), 0.0, 1.0);
    float light = 1.0 - dark * (0.5 - 0.5 * lumen_cos_cycles(phase));

    picture = vec4(source.rgb * light, source.a);
}
