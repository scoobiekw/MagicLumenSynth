// Strobe: cuts the picture to opaque black in time with the master clock
// (scoobiekw/MagicLumenSynth#754). It is lit for the first Pulse width of each Speed beats, counted
// from the clock's beat 0:
//   fract(beat / speed) < pulse_width
// The host's strobe service (services.py) works that out and says only lit or dark: the clock's beat
// as a shader gets it is a 32-bit float, too coarse for the fastest strobe after some hours' running, and
// a shader that reads the clock would draw every frame, where this one draws when the light changes.
// Lit, off or at Pulse width 1 the picture passes unchanged, alpha included; any kind reads as its
// picture. Its Mix is how deep the dark is (the host's blend). Unplugged, the output is transparent.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform int strobe_lit;         // 1: the picture; 0: black

layout(location = 0) out vec4 picture;

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    picture = strobe_lit == 1 ? lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture)
                              : vec4(0.0, 0.0, 0.0, 1.0);
}
