// Media: a video, audio or still file, or a folder of images (lumensynth/media.py,
// media_host.py). The host's media service binds the frame at the play head as a source's
// (shaders/LumenSource.glsl), straight alpha, so a PNG's or HAP Alpha's transparency comes
// through; an audio file shows nothing.
layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(true);
}
