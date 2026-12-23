// Audio In (scoobiekw/MagicLumenSynth#384; lumensynth/audio_host.py): one audio device's analysis
// as pictures, in the layouts shaders expecting audio use. The audio_in service uploads them each
// frame; here they are drawn at the canvas's size, as data (no colour encoding):
//   bands     red low, green mid, blue high, alpha level, 0..1 (the peak since the last frame)
//   spectrum  the spectrum's bins across (0 Hz at the left), every row the same: ISF's audioFFT
//   wave      the latest samples across, 0.5 silence, every row the same (the left channel): ISF's audio
uniform sampler2D audio_spectrum;       // SPECTRUM_BINS x 1, red
uniform sampler2D audio_wave;           // WAVE_SAMPLES x 1, red
uniform vec4 audio_bands;               // low, mid, high, level

layout(location = 0) out vec4 bands;
layout(location = 1) out vec4 spectrum;
layout(location = 2) out vec4 wave;

float across(sampler2D row)             // the texel of `row` under this column
{
    int n = textureSize(row, 0).x;
    int i = min(int(gl_FragCoord.x / resolution.x * float(n)), n - 1);
    return texelFetch(row, ivec2(i, 0), 0).r;
}

void main()
{
    bands = audio_bands;
    spectrum = vec4(vec3(across(audio_spectrum)), 1.0);
    wave = vec4(vec3(across(audio_wave)), 1.0);
}
