// A test module: writes out the host's time as a module sees it.
// R = seconds, G = the beat count, B = BPM, A = beats per bar.
layout(location = 0) out vec4 picture;

void main()
{
    picture = vec4(time, beat, bpm, float(beats_per_bar));
}
