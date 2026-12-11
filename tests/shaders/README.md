# Test shaders

Shaders the tests (`tests/test_lumensynth_shaders.py`) run through the shader host (#172), as they
were published, unedited. `reference/` holds the frames the tests compare with, rendered by this
host and checked by eye (`LUMENSYNTH_UPDATE_REFERENCES=1` writes them again).

## ISF (`isf/`), from the ISF editor's library

| File | Credit (its header's CREDIT) | Source |
|---|---|---|
| Graph Paper.fs | VIDVOX | https://editor.isf.video/shaders/5e7a7f8c7c113618206ddfbe |
| Triple Rotate.fs | by VIDVOX | https://editor.isf.video/shaders/5e7a80257c113618206deb93 |
| Line Screen.fs, .vs | by VIDVOX | https://editor.isf.video/shaders/5e7a802f7c113618206dec6c |
| Optical Flow Distort.fs, .vs | by VIDVOX, based on original implementation by Andrew Benson and v002 | https://editor.isf.video/shaders/5e7a80137c113618206dea1a |
| Bar Transition.fs | http://transitions.glsl.io/transition/a070cbd69e2535e757f1 | https://editor.isf.video/shaders/5e7a7f9e7c113618206de12e |
| Life.fs, .vs | VIDVOX | https://editor.isf.video/shaders/5e7a80437c113618206dee06 |

The `.vs` files are each shader's vertex shader from the same page; the library's default vertex
shader (`isf_vertShaderInit()` alone) isn't kept.
