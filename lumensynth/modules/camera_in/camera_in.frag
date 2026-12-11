// Camera In: a webcam or other UVC camera (virtual cameras too), opaque. `device` names it
// ("any": the first, a real camera before a virtual one; part of a name finds it too, the same
// way); size and fps ask the camera for a mode
// (auto: its own). fps 25 and 50 come after 30 and 60, so a choice's number over OSC stays what
// it was. On Windows an HD size is read with PyAV where it can be (receives.py); decoder auto
// decodes it on NVIDIA's hardware decoder where there is one, software never does.
layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(false);
}
