// Camera In: a webcam or other UVC camera (virtual cameras too), opaque. `device` names it
// ("any": the first; part of a name finds it too); size and fps ask the camera for a mode
// (auto: its own).
layout(location = 0) out vec4 picture;

void main()
{
    picture = lumen_source(false);
}
