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

## Shadertoy (`shadertoy/`), MIT-licensed shaders from shadertoy.com

Each folder holds a shader's tabs (`Image.glsl`, `Buffer A.glsl`...), which the tests paste into
the host tab by tab. The code is as each tab reads on the shader's page. The page's text keeps
no indentation, so the lines start at the margin; GLSL doesn't mind, and nothing else changed.

| Folder | Shader, by | Licence | Source | What it tests |
|---|---|---|---|---|
| disk_distance_2d | "Disk - distance 2D", Inigo Quilez | MIT | https://www.shadertoy.com/view/3ltSW2 | Image only, iMouse |
| deformation_feedback | "Deformation Feedback", Inigo Quilez | MIT | https://www.shadertoy.com/view/Xdd3DB | Buffer A feedback, a picture on iChannel1 (Shadertoy's wood texture; the tests wire a test card) |
| game_of_life | "GameOfLife", Inigo Quilez | MIT | https://www.shadertoy.com/view/XstGRf | Buffer A reading itself (texelFetch, textureSize, iFrame), checked against Conway's rules |

None of the MIT-licensed shaders with a Common tab could be read whole: the page's editor shows
only the lines in view. Common is tested with code written for the tests.

## MilkDrop (`milkdrop/`), written for these tests

Presets written for `tests/test_lumensynth_milkdrop.py` (docs/adr/0006), in MilkDrop 2's format,
so none of them is anyone else's work:

| File | What it tests |
|---|---|
| LumenSynth - Spiral Bloom.milk | per-frame and per-pixel equations, `megabuf` and `loop`, the circular default wave, a custom wave carrying a variable from point to point, a custom shape drawn three times, the outer border, the darkened centre |
| Tests/LumenSynth - Shader Tide.milk | a warp and a composite shader in HLSL (a function, a noise texture, `GetBlur1`, implicit `float4` to `float3`), the line wave, a subfolder as a submenu |
