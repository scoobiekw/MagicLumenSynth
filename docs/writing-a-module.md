# Writing a module

This tutorial takes you from an empty folder to a tested module that shows up in MagicLumenSynth's
add menu, over OSC and on a TouchOSC layout. It is for a developer who is new to the project.
You need to know some Python and some GLSL.

**You need a copy of the source code.** Modules ship inside the app, so the app you download has no
folder to put one in. To try a look without the source, write an ISF or Shadertoy shader instead: the
installed app takes those ([Other kinds of module](#other-kinds-of-module)).

1. [What a module is](#what-a-module-is): the ideas, and what the host does each frame.
2. [Build one: Scanlines](#build-one-scanlines): a worked example, every file in full.
3. [Reference](#reference): the manifest's keys, the shader contract, and the rules.
4. [Pull request checklist](#pull-request-checklist).

Words such as **module**, **instance** and **field** are used as [GLOSSARY.md](../GLOSSARY.md)
defines them. The code is [on GitHub](https://github.com/scoobiekw/MagicLumenSynth). "`may_hold` in
`graph.py`" names the function, class or constant that decides something, so you can search for it. Files
named without a folder are in `lumensynth/`. Where this page and the code disagree, the code is right.

## What a module is

A module is one building block of a picture: it takes pictures or fields in, and sends pictures or
fields out. It is a folder with two kinds of file:

- `manifest.json` says what the module is: its id and version, its ports, and its parameters.
- One or more GLSL fragment shaders draw it.

There is no Python in a module (`lumensynth/manifest.py`). From the manifest alone the host makes
the box in the node graph, the sliders, the OSC addresses, the OSCQuery entries, the TouchOSC
controls and the values saved in a patch.

Some words you will meet:

| Word | Meaning |
|---|---|
| **Instance** | One use of a module in a patch, with its own name, values and seed. |
| **Port**, **wire** | A port is a module's input or output. A wire joins an output to an input. |
| **Kind** | What a wire carries: a picture, or a field (phase, coordinates or polarization). |
| **Field** | A quantity per pixel that isn't a color. |
| **Parameter** | One setting, in real units, with a range and a default. |
| **Effect** | A module with a picture input and a picture output. |
| **Group**, **Control** | A Group shows several instances as one box. A Control is a parameter shown on it. |
| **Patch** | A saved graph: instances, wires, values, and the version of each module. |

### What the host does each frame

1. **It moves the parameters on.** Floats glide to their new values, rate parameters add up, and
   modulators swing (`lumensynth/params.py`).
2. **It decides who runs.** An instance runs if its picture reaches an Output or a Viewer that is
   showing (and a Tracker always runs). The rest are idle (`lumensynth/on_air.py`),
   and soon hold no picture of their own ([ADR 0018](adr/0018-an-idle-module-has-no-pictures-of-its-own.md)).
3. **It runs them in wire order**, each after what feeds it. In a loop, one wire carries the
   previous frame (`_ordered` in `graph.py`).
4. **It skips work where it can** (`_run` in `graph.py`):
   - a bypassed instance, or an Effect at rest (Mix at 0, or every value neutral where its manifest
     names them: `rests`), has no pass, and its main input goes straight on (nothing, without one);
   - a module that cuts (`cuts`: a Mixer landed on one side) has no pass while its picture is one
     of its inputs, and that input goes straight on;
   - an instance whose parameters and inputs haven't changed **holds**: it keeps its last picture.
5. **It draws the others.** Each one is a full-screen pass: the host sets the uniforms, binds the
   wires as textures, and runs your shader once per pixel into textures of the canvas's size
   (`_pass` in `graph.py`).

If your shader doesn't compile, the app keeps running. The instance passes its input through and
shows the error (`_passthrough` in `graph.py`).

## Build one: Scanlines

Scanlines darkens a picture in soft, evenly spaced lines, like an old video monitor. It is small,
but it uses the things most modules need: a picture input, a range on a log curve, an angle, a rate
parameter and a field-driven parameter.

The finished files are in [docs/examples/](examples/), and
`tests/test_lumensynth_scanlines.py` runs them in CI. It isn't in the app, because a Pattern and
a Mixer set to multiply already make the same picture. To skip the typing, copy the folder and go
to [step 4](#4-see-it-in-the-app):

```powershell
Copy-Item -Recurse docs\examples\scanlines lumensynth\modules\scanlines
```

### 1. Set up

You need Python 3.12 and a GPU with OpenGL 3.3. In a clone of the repo, on Windows:

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r requirements\app-windows.txt -r requirements\dev.txt
```

```powershell
.venv\Scripts\Activate.ps1
```

On a Mac, install `requirements/app-macos.txt` in place of `app-windows.txt`. Then work on a branch
of your own.

### 2. The smallest version that draws

Make the folder `lumensynth/modules/scanlines/`. The host looks at every folder there that has a
`manifest.json` when it starts (`Registry` in `manifest.py`). There is nothing to register.

`lumensynth/modules/scanlines/manifest.json`:

```json
{
  "id": "scanlines",
  "version": "0.1.0",
  "name": "Scanlines",
  "inputs": [{"id": "picture", "kind": "picture", "name": "Picture"}],
  "outputs": [{"id": "picture", "kind": "picture", "name": "Picture"}],
  "mix": true,
  "passes": [{"fragment": "scanlines.frag"}]
}
```

`"mix": true` asks the host for a wet/dry **Mix**, as the app's other Effects have. The host adds
the parameter and does the blend, and your shader never sees it (`_mixed` in `graph.py`).

`lumensynth/modules/scanlines/scanlines.frag`:

```glsl
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

layout(location = 0) out vec4 picture;

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec4 source = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
    float row = resolution.y - gl_FragCoord.y;                  // 0 at the top
    picture = vec4(source.rgb * (mod(row, 24.0) < 12.0 ? 1.0 : 0.3), source.a);
}
```

- Don't write a `#version` line or declare `resolution`. The host puts those, and
  `lumen_picture()`, in front of your code (`PRELUDE` in `prelude.py`).
- The port's id, `picture`, gives you three uniforms: `in_picture` is the wire, `plug_picture` is 1
  when something is wired in, and `kind_picture` says what kind it is.
- Any output can be wired to any input, so you may be given a field. `lumen_picture()` turns any
  kind into a picture (`lumen_picture` in `prelude.py`).
- Pictures are linear light, premultiplied by alpha. Here the light is scaled and the alpha is kept.

To see it, you need a patch. Save this one as `docs/examples/scanlines.json`, if it isn't there. Its
three parameters don't exist yet, so for now the host ignores them:

```json
{
  "format": 5,
  "canvas": [1280, 720],
  "instances": [
    {"id": "scanlines1", "module": "scanlines", "version": "0.1.0", "name": "Scanlines", "position": [260, 0],
     "params": {"darkness": 0.8, "count": 24, "angle": 10, "roll": 2}},
    {"id": "solid1", "module": "solid", "name": "Solid", "position": [0, 0], "params": {"color": "#ff9a3c"}},
    {"id": "out1", "module": "video_out", "name": "Video Out", "position": [520, 0], "params": {"sender": "Scanlines example"}}
  ],
  "wires": [
    {"from": ["solid1", "picture"], "to": ["scanlines1", "picture"]},
    {"from": ["scanlines1", "picture"], "to": ["out1", "picture"]}
  ],
  "perform": [
    {"param": ["scanlines1", "darkness"]},
    {"param": ["scanlines1", "count"]},
    {"param": ["scanlines1", "roll"]}
  ]
}
```

Render one frame:

```powershell
python -m lumensynth --patch docs/examples/scanlines.json --out frame.png --time 1
```

Open `frame.png`: it is orange, with hard-edged darker bands across it. Two things to know about `--out`:

- It saves the main output of the **first** instance in the patch's `instances` list. That is why
  Scanlines comes first above. Put your module there.
- It draws one frame only. A Media, Camera or other received picture hasn't arrived by then, so it
  comes out **black**. Feed your module a Solid or a Pattern here, and try a real picture [in the app](#4-see-it-in-the-app).

[Patches](#patches) says what the keys in the file mean.

If the shader doesn't compile, the picture is plain orange and the GLSL error is printed. Line
numbers there count the host's lines too, so they are higher than in your file.

### 3. Give it parameters

The first version has two problems. Its lines are measured in pixels, so they change with the canvas
size, and nobody can play it. Here are the finished files.

`lumensynth/modules/scanlines/manifest.json`:

```json
{
  "id": "scanlines",
  "version": "0.1.0",
  "name": "Scanlines",
  "inputs": [
    {"id": "picture", "kind": "picture", "name": "Picture"}
  ],
  "outputs": [
    {"id": "picture", "kind": "picture", "name": "Picture"}
  ],
  "parameters": [
    {"id": "darkness", "perform": true, "type": "float", "range": [0, 1], "default": 0.5, "group": "Lines", "field": true,
     "tip": "How dark the lines are: 0 none, 1 black in the middle of each. A field wired in here darkens them more where it is bright"},
    {"id": "count", "perform": true, "type": "float", "unit": "lines", "range": [4, 200], "curve": "log", "default": 40, "group": "Lines",
     "tip": "How many lines fit in one frame height"},
    {"id": "angle", "type": "float", "unit": "°", "range": [-90, 90], "default": 0, "group": "Lines",
     "tip": "Which way the lines run: 0 level, positive turning them clockwise"},
    {"id": "roll", "perform": true, "type": "float", "unit": "lines/s", "range": [-10, 10], "default": 0, "group": "Lines", "rate": true,
     "tip": "How fast the lines move: positive down the frame (at Angle 0), negative up, 0 still"}
  ],
  "mix": true,
  "passes": [
    {"fragment": "scanlines.frag"}
  ]
}
```

`lumensynth/modules/scanlines/scanlines.frag`:

```glsl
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
```

What to notice:

- **A parameter's id is its uniform's name.** A float arrives as a `float`, already gliding.
- **Darkness is field-driven** (`"field": true`). It has a slider, and it also takes a wire. The host
  writes `drive_darkness()` for you, in front of your code, which adds the wire's value at this pixel, times a depth
  (`DRIVE` in `graph.py`). The result can leave the range, so the shader clamps it.
- **Roll is a rate** (`"rate": true`). The performer sets a speed in lines a second. The shader
  gets the distance moved so far, so a change of speed never makes the lines jump. Don't multiply
  by `time` yourself.
- **Count is on a log curve**, so the slider is as useful from 4 to 20 as it is from 40 to 200.
- **Lengths are in frame heights**, so the picture is the same at any canvas size.
- **+y is down, and a positive angle turns clockwise.** GL's y runs up, so the shader turns it over
  once, where it works out `p`.
- **`"perform": true`** marks the few parameters worth playing live.

### 4. See it in the app

Start a copy of your own. It uses throwaway settings and free ports, so it never touches the
settings or the patch of a MagicLumenSynth you already use:

```powershell
powershell -File tools\own_copy.ps1 -Window -Extra "--patch docs/examples/scanlines.json"
```

It prints its process id, its page's address, its ports, and how to stop it. In the window:

- Right-click the node graph. **Scanlines** is under **Process**. The host chose that heading from
  the ports: one picture in, one picture out (`category` in `node_graph.py`).
- The Parameters pane has a **Lines** section with your four parameters. Hover over a label to read
  its tip. The host added **mix**, **half size** and **bypass**. (OSCQuery also lists `glide`,
  `preset` and `defaults`: actions every instance has.)
- The box has a small **darkness** port under **Picture**. That is the field-driven parameter.

Modules are read when the app starts. After you edit a manifest or a shader, stop the copy and start
it again:

```powershell
powershell -File tools\own_copy.ps1 -Stop <the pid it printed>
```

### 5. Play it over OSC

Every parameter answers at `/lumensynth/<instance>/<parameter>`. Use the `osc` port that your copy
printed (9200 here; a normal copy uses 9010):

```powershell
python -c "import socket; from lumensynth.osc import build_message; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(build_message('/lumensynth/scanlines1/count', 100.0), ('127.0.0.1', 9200))"
```

The lines get finer. Read the value back from the `oscquery` port (9400 here):

```powershell
Invoke-RestMethod "http://127.0.0.1:9400/lumensynth/scanlines1/count?VALUE"
```

You get these addresses for free (the top of `lumensynth/host.py` lists them all):

| Address | What it does |
|---|---|
| `/lumensynth/scanlines1/count 100` | sets the value, in its real unit |
| `/lumensynth/scanlines1/count/norm 0.5` | sets it from 0 to 1, through the curve |
| `/lumensynth/scanlines1/count/now 100` | sets it with no glide |
| `/lumensynth/scanlines1/darkness/depth 1` | how strongly the wired field counts |
| `/lumensynth/scanlines1/roll/halve`, `/double` | a rate's ÷2 and ×2 buttons |
| `/lumensynth/scanlines1/count/reset` | back to the value in the patch as last saved |

### 6. See it on TouchOSC

**File > Export TouchOSC layout for this patch** draws a layout from the patch. You can also get it
from `/touchosc/patch.tosc` at your copy's page address. A module's parameters are on it when:

- they are in the **Perform view** (right-click a parameter > **Show in Perform view**). The example
  patch has Darkness, Count and Roll there, under `"perform"`;
- they are a **Group**'s Controls; or
- they are marked for performance and a Matrix router routes the module. Your `"perform": true`
  sets the marks a new instance starts with.

Floats become faders on their `/norm` address, and an Effect's Bypass gets a button beside them. The
**web controller** draws the same layout in a browser (`lumensynth/web_controller.py`), so there
is nothing more to do for it.

### 7. Test it

Tests load a small patch into a headless `Host`, run a frame, and check the pixels. Work out what the
pixels should be from what you said the module does, not by repeating the shader's formula
([CODING_STANDARDS.md](../CODING_STANDARDS.md), "Tests at the seams").

`tests/test_lumensynth_scanlines.py`:

```python
"""Scanlines, the example module of docs/writing-a-module.md, through the headless Host. The spec:
Darkness 0 leaves the picture as it was; at 1 the light falls to nothing half a line from the
frame's centre and is whole at the centre; Count lines fit in a frame height; Angle turns the
lines clockwise; Roll moves them down, that many lines a second; a field into Darkness darkens
only where it is bright; alpha is kept."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
EXAMPLES = os.path.join(ROOT, "docs", "examples")       # where Scanlines is; a module that ships is in MODULES_DIR
W, H = 96, 64                                           # landscape, so a mistake with the aspect shows


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, field=None, **params):
    """A half-transparent white picture through Scanlines (`fx`) into a Video Out. `field` is
    (module, output port, params) wired into Darkness, at depth 1."""
    patch = {"format": 3,
             "instances": [{"id": "white", "module": "swatch", "params": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 0.5}},
                           {"id": "fx", "module": "scanlines", "params": params, "depth": {"darkness": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["white", "picture"], "to": ["fx", "picture"]},
                       {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    if field:
        module, port, field_params = field
        patch["instances"].insert(0, {"id": "field", "module": module, "params": field_params})
        patch["wires"].append({"from": ["field", port], "to": ["fx", "darkness"]})
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES, EXAMPLES])
    host.load_patch(patch)
    return host


def light(host, t=0.0):
    """How much of the picture's light Scanlines lets through at each pixel at `t` seconds, top row
    first; checks alpha on the way."""
    host.set_time(t)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    out = host.read_output("fx")
    np.testing.assert_allclose(out[..., 3], 0.5, atol=1e-3)
    return out[..., 0] / 0.5


def test_darkness_0_leaves_the_picture_as_it_was(ctx):
    with make_host(ctx, darkness=0.0) as host:
        np.testing.assert_allclose(light(host), 1.0, atol=1e-3)


def test_the_lines_are_level_and_count_of_them_fit_in_a_frame_height(ctx):
    # 4 lines in 64 rows: 16 rows a line, whole light at the centre (between rows 31 and 32) and
    # none 8 rows either side of it
    with make_host(ctx, darkness=1.0, count=4.0) as host:
        got = light(host)
    np.testing.assert_allclose(got, np.broadcast_to(got[:, :1], got.shape), atol=1e-3)      # level
    rows = got[:, 0]
    assert rows[31] > 0.98 and rows[32] > 0.98
    dark = [int(r) for r in range(H) if rows[r] < 0.02]
    assert dark == [7, 8, 23, 24, 39, 40, 55, 56]


def test_a_positive_angle_turns_the_lines_clockwise(ctx):
    # level lines turned 45 degrees clockwise fall from the top left to the bottom right, so the
    # light along that diagonal is the same all the way
    with make_host(ctx, darkness=1.0, count=4.0, angle=45.0) as host:
        got = light(host)
    down = [got[H // 2 + k, W // 2 + k] for k in range(-25, 25)]
    up = [got[H // 2 - 1 - k, W // 2 + k] for k in range(-25, 25)]
    assert np.ptp(down) < 0.01
    assert np.ptp(up) > 0.9


def test_roll_moves_the_lines_down_that_many_a_second(ctx):
    # a quarter of a line, 4 rows, after a quarter of a second at 1 line/s
    with make_host(ctx, darkness=1.0, count=4.0, roll=1.0) as host:
        start = light(host, 0.0)
        moved = light(host, 0.25)
    np.testing.assert_allclose(moved[4:], start[:-4], atol=0.01)


def test_a_field_darkens_only_where_it_is_bright(ctx):
    # phase_source's seam: 0 on the left half, 1 on the right
    with make_host(ctx, field=("phase_source", "phase", {"seam": 1.0}), darkness=0.0, count=4.0) as host:
        got = light(host)
    np.testing.assert_allclose(got[:, :W // 2], 1.0, atol=1e-3)
    assert got[:, W // 2 + 2:].min() < 0.02


def test_it_may_hold_and_answers_over_osc(ctx):
    with make_host(ctx) as host:
        assert may_hold(host.graph.instances["fx"].manifest)
        light(host, 0.1)
        light(host, 0.2)
        assert "fx" in host.graph.held                      # nothing changed: it keeps its picture
        assert host.apply_control_message("/lumensynth/fx/darkness/norm/now", [0.0])
        np.testing.assert_allclose(light(host, 0.3), 1.0, atol=1e-3)
        assert "fx" not in host.graph.held
```

**Take `EXAMPLES` out of `module_dirs` to test your own copy.** The repo's Scanlines lives in
`docs/examples`, so its test adds that folder. When two folders hold the same id and version, the
later one wins without a word (`Registry` in `manifest.py`), so with `EXAMPLES` there the test would run the
finished example and not the files you wrote in `lumensynth/modules`.

`tests/lumensynth_modules/` has small modules made for tests. Each one's shader says what it draws. The most useful:

| Module | Output | What it gives | Parameters |
|---|---|---|---|
| `swatch` | `picture` | a flat color, given in **sRGB** from 0 to 1. The wire carries it as linear light, premultiplied by `a`, so work out what you expect from that | `r`, `g`, `b`, `a`, `split` |
| `markers` | `picture` | colored squares at known places | none |
| `phase_source` | `phase`, and `pair` for two phases | a field whose value you know at every pixel | `freq_x`, `freq_y`, `seam`, `amplitude`, `coverage` |

```powershell
python -m pytest tests/test_lumensynth_scanlines.py
```

### 8. Tell the lists

Two tests list modules by name, so that a change to the lists is always on purpose. With Scanlines
in `lumensynth/modules`, both fail until you add it:

| Test | Add your module when |
|---|---|
| `tests/test_lumensynth_hold.py` | it may hold ([Holding still](#holding-still)) |
| `tests/test_lumensynth_mix.py` | its manifest says `"mix": true` |

The entry is your module's id, in quotes, in the set each test compares with: `assert holding == {"blur", "color", ...}`
in the first and `assert mixed == {"color", "delay", ...}` in the second.

If your module has a `choice` parameter, `tests/choice_order.json` needs its choices too. The test's
message gives you the line to add (`tests/test_choice_order.py`).

Now run the checks CI runs:

```powershell
python -m ruff check .
```

```powershell
python -m pytest -n 8 -m "not timing"
```

```powershell
python -m pytest -m timing
```

That is a whole module. The rest of this page is for looking things up.

## Reference

### The manifest

`lumensynth/manifest.py` checks every manifest as it loads, and a mistake stops the app from starting
with a message that names the file. **It ignores keys it doesn't know.** A misspelled key, such as
`"preform"`, does nothing and says nothing.

#### Top level

| Key | Value |
|---|---|
| `id` | Lowercase letters, digits and `_`, starting with a letter (`_ID` in `manifest.py`). Patches and OSC use it, so it is for good. |
| `version` | `"MAJOR.MINOR.PATCH"` (`_VERSION` in `manifest.py`). See [Versions](#versions-and-old-patches). |
| `name` | What the performer sees. Without it, the id. |
| `search` | Other words the add menu's search finds the module by, such as Geometry's `["crop"]`. Matches by name are listed first (`menuSearch` in `page/menus.js`). |
| `inputs`, `outputs` | Lists of ports. The first of each is the **main** one (but see an input's `main`, [below](#ports)). |
| `parameters` | A list of parameters. |
| `passes` | A list of passes. The last one draws the outputs. A module with outputs needs one, and a module without outputs has none (`load_manifest` in `manifest.py`). |
| `mix` | `true` on an Effect: the host adds Mix. The main input and output must both be pictures (`_check_mix` in `manifest.py`). |
| `rests` | A float's id, on a module with `mix`. While it is at the low end of its range, the Effect has no pass, as at Mix 0 (a Blur's Amount). This form looks at the slider alone, so don't name a field-driven parameter in it: a wired field would do nothing at the low end (`at_rest` in `manifest.py`). Or the module's neutral values, `{"<parameter id>": <value>, ...}`: while every one of them is at its value the Effect has no pass, at any Mix (Color and Geometry; [below](#resting-and-cutting)). |
| `cuts` | `true`, or a list of `{"parameter": "<float id>", "at": n}` and `{"parameter": "<choice or toggle id>", "in": [...]}`. While `unread` leaves one wired input in the picture and each of those holds, the module has no pass and what reads it reads that input's wire (the Mixer landed on one side, a Compositor showing one layer alone; [below](#resting-and-cutting)). |
| `renamed` | `{"old_id": "new_id"}`: parameters that still answer to their old ids (`_renamed` in `manifest.py`). |
| `services` | Names of host services ([below](#host-services)). |
| `history` | Past frames to keep ([below](#history)). |
| `tip` | When to use it: shown above its name and id in the add menu's tooltip. |

#### Ports

| Key | Value |
|---|---|
| `id` | As a module's id. Input and parameter ids share one set of names, with no repeats (`load_manifest` in `manifest.py`). An input and an output may share an id. |
| `kind` | `picture`, `phase`, `coordinates` or `polarization` (`KINDS` in `prelude.py`). On an input it is what you expect. Any kind can still be wired in. |
| `name` | The label. Without it, the id. |
| `main` | On a first input: `false` if it isn't the module's main input (a Countdown's Picture). The module then has none: bypassed it gives nothing instead of passing that input on, and it is still listed as a source (`main_input` in `manifest.py`). |
| `pair` | On a phase output: `true` if it carries two phases, or `{"parameter": "<choice id>", "in": [...]}` if that depends on a choice. |
| `grows` | `true` on a picture port: a row of ports, `<id>1`, `<id>2` and so on, that always has one spare. |
| `most` | The most ports a growing row can have. |
| `unread` | On an input: `{"parameter": "<float id>", "at": n}`. While that float is exactly `n` (or, with `"at": [low, high]`, anywhere from low to high), the input isn't in the picture, so what feeds it needn't run (the Mixer's B over the first twentieth of the crossfade). |

#### Parameters

Every parameter has an `id`, a `type`, and (but for a trigger) a `default`.

| Type | Needs | In the shader |
|---|---|---|
| `float` | `range`: `[low, high]`, with the default inside it | `float` |
| `choice` | `choices`: a list with the default in it, or `choices_from`: the name of a list the app keeps (`"feeds"`, a Viewport Out's) | `int`, its place in the list |
| `toggle` | a `true` or `false` default | `int`, 0 or 1 |
| `trigger` | nothing | `int`, how many times it has fired |
| `color` | a `"#rrggbb"` default, in sRGB | `vec3`, linear light |
| `text` | a default of 1 to 255 characters | not there: it is for a host service |

A parameter's id is a uniform's name, so some are refused and stop the app from starting:

- the host's own uniforms: `resolution`, `time`, `seed`, `beat`, `bpm` and `beats_per_bar`;
- `mix`, on a module with Mix, and `history_precision`, on one with a history;
- anything that starts with `gl_` or has `__` in it;
- GLSL's keywords and the words it reserves (`GLSL_RESERVED` in `manifest.py` has them all). The ones that are easy to pick by
  accident are `active`, `buffer`, `common`, `filter`, `fixed`, `flat`, `half`, `long`, `partition`, `patch`, `sample`, `shared`,
  `short`, `smooth` and `template`.

Keys any type can have:

| Key | Value |
|---|---|
| `group` | The heading it sits under in the Parameters pane. (This has nothing to do with a Group.) |
| `tip` | A sentence or two for the performer, shown on the label and in OSCQuery. |
| `name` | Its label, where that isn't its id read as words. Its address stays its id's. |
| `unit` | A label, such as `"nm"`, `"s"` or `"°"`. The host doesn't convert anything. |
| `perform` | `true` marks it for performance. Mark a few: a test holds the modules it lists to 14 at most (`tests/test_lumensynth_performance_marks.py`). |
| `shown_by` | Show it only while a toggle is on (`"<toggle id>"`), or a choice is one of some (`{"parameter": "<choice id>", "in": [...]}`). |
| `quantize` | Its changes wait for the master clock: `"immediate"`, `"next_beat"`, `"next_bar"`, `"global"` (the global Quantize, #903), or the id of a choice whose choices are those. Not on `text`. |
| `per_port` | The id of a growing row: one copy of the parameter for each port. Not on a trigger, text or a field-driven float. |
| `per_item` | `"surfaces"`: one copy for each of a Viewport Out's surfaces. Value parameters only, and not with `field`, `rate`, `follows` or `per_port`. |

Keys for a float:

| Key | Value |
|---|---|
| `curve` | `"linear"` (without it) or `"log"`. A log range must be above 0. |
| `glide` | Seconds it takes to reach a new value. Without it, 0.05 (`DEFAULT_GLIDE` in `manifest.py`). |
| `field` | `true`: it also takes a wire. Read it with `drive_<id>(<id>)`. |
| `rate` | `true`: a speed per second. `"per_bar"`: a speed per bar of the master clock. The shader gets the position ([Rates](#rates)). |
| `whole` | `true`: whole numbers only, with no glide. |
| `follows` | `"stage_white"`, `"canvas_width"` or `"canvas_height"`: takes the host's value until the instance sets its own. |
| `down` | `true` on a Y that moves things down the picture as it rises: a controller's XY pad turns it over, so dragging up moves them up. |
| `absorbs` | `{"rate": "<rate id>", "per_turn": n}`: setting it folds in what the rate has added (Geometry's Rotate and Spin). |
| `around` | `true`: its two ends are the same place, so a value or a modulator past one comes in at the other (Color's Hue shift, 0 and 360). |
| `weighs` | A list of floats this one gives inertia to, in seconds (Geometry's Weight). |
| `bend` | `{"rate", "while", "seconds"}`: it follows a rate's direction (Pattern's Curl). |

Keys for a trigger:

| Key | Value |
|---|---|
| `takes` | A float's id. An argument sent with the trigger sets that float first. |
| `swaps` | Two parameters of one type, whose values change places. |
| `fade` | `{"parameter": "<float id>", "beats": "<choice id>"}`: moves the float to the far end of its range over that many beats (the Mixer's Auto). |

Keys for a choice:

| Key | Value |
|---|---|
| `renamed_choices` | `{"old": "now"}`: a choice renamed in place still answers to its old name. |
| `retired_choices` | Choices that still work in old patches but are no longer offered. |

Keys for a text:

| Key | Value |
|---|---|
| `multiline` | `true`: it holds several lines. The Parameters pane gives it a text box (Shift+Enter starts a new line, Enter applies), and every line ending that comes in (`\r\n`, `\r`) is kept as `\n`. It holds 2000 characters, where a one-line field, which the parameter is without this, holds 255. |

How to choose:

- **Range:** the whole range is the travel of a fader (`/norm`). Pick one that is
  useful from end to end, not the widest that works.
- **Choices:** add new ones **at the end** only. A choice travels as its place in the list, so a new
  one in the middle changes what the later ones mean (`tests/test_choice_order.py`).
- **X and Y:** name a pair `<something>_x` and `<something>_y`. TouchOSC then draws them as one XY
  pad (`xy_pair` in `touchosc_export.py`).
- **Text** has no control on TouchOSC. Every other type does (`CONTROLS` in `touchosc_export.py`).

#### Rates

A rate's position starts at 0 when the patch loads and adds up from there. It never wraps, and it stays where it is when the
speed goes to 0.

- **Use it so that whole steps repeat**, such as `fract(roll)` or an angle in turns. Then it can grow for a whole show.
- **It gets coarser as it grows**, because the shader sees it as a 32-bit float. At 10 lines a second it moves in steps of about
  0.004 of a line after an hour. Keep the range no faster than it needs to be.

#### Passes

Most modules have one pass. A blur, say, needs more: each pass before the last draws into a named
**target**, and later passes read it as `pass_<target>`. Blur is a good example to read.

| Key | Value |
|---|---|
| `fragment` | The GLSL file, in the module's folder. |
| `include` | Files put in front of it, looked for in the module's folder and then in `shaders/` (`_include` in `manifest.py`). |
| `vertex` | The last pass only: `{"file", "include"}`, a vertex stage of its own, for what is the same over the whole frame (the Mixer's `reveal.vert` measures a picture once). It has 16 textures of its own. |
| `target` | The name it draws into. Every pass but the last has one, and the last never does. |
| `format` | `"rgba16f"` (without it) or `"rgba32f"`, for positions and the like. |
| `scale` | A whole number from 1 to 8: the target is the canvas's size divided by it. |
| `repeat` | How many times to run it, 1 to 64, or a float's id. |
| `max_repeat` | The most runs, needed when `repeat` is a float's id. |
| `when` | Run only while `{"parameter": "<choice or toggle id>", "in": [...]}` or `{"parameter": "<float id>", "above": n}` holds. A list means any of them. |
| `when_wired` | An output's id, or a list: run only while one of them is being drawn. |

A pass before the last declares one output, at `location = 0`. It can read only targets drawn before
it, or its own, which holds what the last run left there (`_prepasses` in `manifest.py`). In a pass with a
`scale`, `gl_FragCoord` counts the target's pixels but `resolution` is still the canvas's.

If you include a file from `shaders/` that no module used before, add it to both build scripts, or
the built app won't find it. A test checks (`tests/test_release_workflows.py`).

#### History

`"history": [{"id": "past", "of": "output", "frames": 1}]` keeps past frames for the shader to read
by age: `history_past(1.0)` is this pixel one frame ago. `of` is an input's id, or `"output"`. `port`
picks an output other than the main one. `frames` is a number, or a float's id together with
`max_frames`. The frames come out of a memory budget the performer sets. `lumensynth/history.py`
has the rest, and Feedback and Delay are examples.

#### Host services

Some modules need work a shader can't do, such as receiving video or building a table of colors. The
host does it in Python, and the manifest asks for it by name, as Interference does with
`"services": ["light"]`. `lumensynth/services.py` describes each one and the uniforms it sets.

A new service is a change to the host, not only a module. Open an issue before you start one.

### The shader contract

This is what the host puts in front of every shader, so don't declare any of it again:

```glsl
#version 330 core
const int KIND_PICTURE = 0;
const int KIND_PHASE = 1;
const int KIND_COORDINATES = 2;
const int KIND_POLARIZATION = 3;
uniform vec2 resolution;
uniform float time;
uniform int seed;
uniform float beat;
uniform float bpm;
uniform int beats_per_bar;
float lumen_cos_cycles(float t)
vec4 lumen_picture(vec4 v, int kind)
vec3 lumen_encode_srgb(vec3 c)
float lumen_scalar(vec4 v, int kind)
```

After those come the functions and samplers your manifest asks for, and then your code. So every one of them can be
called from your own functions as well as from `main()`. For a field-driven `warp`, the host adds:

```glsl
uniform sampler2D field_warp;
uniform int plug_warp;
uniform int kind_warp;
uniform float depth_warp;
float drive_warp(float v)       // v + depth_warp x lumen_scalar(the wire at this pixel, kind_warp); v when unwired
```

You declare the rest yourself, where you use it: `uniform float warp;` for the slider, and `in_`, `plug_`, `kind_`
and `pair_` for each input port.

What each name is:

| Name | What it is |
|---|---|
| `resolution` | The canvas's width and height, in px (half that at [Half size](#bypass-and-half-size)). |
| `seed` | The instance's own whole number, from 0 to 2147483647. Start any randomness from it, so two instances differ and a patch always looks the same ([Randomness](#randomness)). |
| `time`, `beat`, `bpm`, `beats_per_bar` | The clocks. Naming one stops the module holding ([below](#holding-still)). Use a rate parameter for movement. |
| `in_<port>`, `plug_<port>`, `kind_<port>`, `pair_<port>` | An input's wire, whether it is wired, its `KIND_...`, and whether it carries two phases. |
| `in_<row>1`, `in_<row>2`, ... | A growing input's ports, numbered from 1, each with its own `plug_`, `kind_` and `pair_`. A `per_port` parameter on that row is numbered the same way: `<parameter>1`, `<parameter>2`. |
| `port_index`, `port_<parameter>` | On a growing output, the pass runs once for each port that is read: the port's number, from 1, and its copy of a `per_port` parameter. Declare one output, at `location = 0`. A growing output is its module's only output, with one pass. |
| `<parameter>` | Each parameter but text. |
| `drive_<parameter>(v)` | `v` plus the depth times the wired field at this pixel. |
| `pass_<target>`, `pass_index`, `pass_count` | A target, and which run this is of how many (in the passes before the last). |
| `history_<id>(age)`, `history_<id>(age, at)`, `history_<id>_count` | Past frames. |
| `lumen_picture(v, kind)`, `lumen_scalar(v, kind)` | Any wire's value as a picture, or as one number. |
| `lumen_cos_cycles(t)` | `cos(2 pi t)`, accurate on drivers whose own `cos` isn't. There is only this one, for a float. For a sine, use `lumen_cos_cycles(t - 0.25)`. |
| `lumen_encode_srgb(c)` | Linear light to sRGB. |

The top of `lumensynth/graph.py` says all this in full.

Rules:

- **Outputs:** declare every one, in the manifest's order, as `layout(location = 0) out vec4 name;`,
  `layout(location = 1) ...`. The host looks for that form, and drops the outputs nobody reads
  (`_variant` in `graph.py`).
- **Exactly one `void main()`.** With Mix, the host renames it and calls it from its own (`_mixed` in `graph.py`). Other
  functions beside it are fine.
- **Check `plug_<port>` first.** An unplugged input reads as one transparent black pixel. An Effect with nothing
  wired gives `vec4(0.0)`.
- **Read wires with `texelFetch`.** Their textures aren't smoothed. To read between
  pixels, blend the four around the point yourself ([below](#reading-between-pixels)). Targets are smoothed, so
  `texture()` works on those.
- **An input is the size of your pass**, at Half size too: the host makes it smaller first. So
  `texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0)` is this pixel. The exception is a pass with a `scale`, whose
  inputs are still full size.
- **Pictures are linear light, premultiplied.** Values above 1 are allowed and come through.
- **A field's alpha is its coverage:** how much of the field there is at this pixel.

#### Reading between pixels

A module that moves the picture reads it at places that fall between pixels. This is how Twirl does it:

```glsl
vec4 tap(ivec2 i, ivec2 size)           // one source texel, clamped at the edges
{
    return lumen_picture(texelFetch(in_picture, clamp(i, ivec2(0), size - 1), 0), kind_picture);
}

vec4 bilinear(vec2 p, ivec2 size)       // the source at p (pixels), between its texels
{
    vec2 t = p - 0.5;
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    return mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
               mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}
```

Call it with a place in pixels, y up as `gl_FragCoord` has it: `bilinear(p, ivec2(resolution))`.

`texelFetch` outside the picture gives you nothing you can rely on, so decide what shows there. Repeating the edge pixel, as
`clamp` does here, is the usual choice. If your module can pull the edges far into the frame, give the performer an **Edge** choice,
as Displace and Geometry do (clamp, mirror, repeat or black).

#### Randomness

Mix the seed up in whole numbers first. A float holds only its first 24 bits, so `fract(float(seed) * 0.618)` gives 0 for almost
every instance. This gives a number from 0 up to 1:

```glsl
float random(uint n)
{
    n = (n ^ (n >> 16)) * 0x45d9f3bu;
    n = (n ^ (n >> 16)) * 0x45d9f3bu;
    n ^= n >> 16;
    return float(n >> 8) / 16777216.0;
}
```

Call it with `random(uint(seed))`, and `random(uint(seed) + 1u)` for a second number.

#### What each kind holds


| Kind | Red | Green | Blue | Alpha |
|---|---|---|---|---|
| `picture` | red | green | blue | alpha |
| `phase` | phase, in cycles | second phase, if a pair | amplitude | coverage |
| `coordinates` | x | y | | coverage |
| `polarization` | retardance, in waves | fast axis, in turns | | coverage |

Shared code in `shaders/`: `MoireField.glsl` (patterns and blending), `LumenMask.glsl`,
`LumenBlend.glsl` and `LumenReveal.glsl` (blend modes), `LumenLight.glsl` (light, with the `light` service),
`LumenKey.glsl` (keying), `LumenSource.glsl` (received video) and `LumenPaint.glsl` (Edges' Paint and Watercolor's
Painted wash: a shared file takes what differs between its modules from a function each defines before it).

### Patches

A patch is a JSON file. You need only a little of it to try or test a module:

| Key | What it is |
|---|---|
| `format` | The version of the file format, now 5. Older numbers still open, which is why some tests say 3. Write 5 in a new file. |
| `canvas` | Width and height in px. Without it, the app keeps the size it has. |
| `instances` | A list. Each has an `id` and a `module`, and may have a `version` (without it, the newest), `name`, `seed`, `params`, `depth` (how strongly a wired field counts, by parameter) and `position` (its box's place in the node graph). |
| `wires` | A list of `{"from": ["<instance>", "<output>"], "to": ["<instance>", "<input or field-driven parameter>"]}`. |
| `perform` | The parameters in the Perform view, in order. |

Parameters you leave out take their defaults. Media's `file` may be a full path. A relative one is looked for from the folder
you start the app in, and then in `patches/`. The top of `lumensynth/host.py` describes the rest of the format.

### Coordinates and units

From [CODING_STANDARDS.md](../CODING_STANDARDS.md), the contract every module shares: **+x moves
right, +y moves down, and a positive angle turns clockwise.**

- `gl_FragCoord.y` runs **up**. Turn it over once, where you work out your position.
- Measure lengths in frame heights, as Twirl and Thin film do, or by the canvas's long side, as
  Pattern does to match Magic Moire Studio. Say which in the tip. Avoid px.
- Place points from 0 to 1 from the frame's top left, as Twirl's Center X and Center Y do.
- **Feedback is an exception, so don't copy it:** its Rotate turns counterclockwise, and its Offset Y and Pivot Y count up.
- Test on a canvas that isn't square, so a mistake with the aspect ratio shows.

### Holding still

An instance that **may hold** costs the GPU nothing while its parameters and inputs stay the same.
`may_hold` in `graph.py` decides it from the module. All of these must be true:

- it has an output;
- it comes from a module folder, and isn't an imported shader or plugin;
- it keeps no history;
- no shader of it names `time`, `beat`, `bpm` or `beats_per_bar`;
- no pass before the last reads its own target;
- every service it uses is marked `still` (`still` in `services.py`).

There is nothing to switch on, but you can lose it by accident. The check looks for the clocks' names
as words anywhere in the code, included files too, and skips only comments. **A variable of your own
called `time` or `beat` stops the module holding.**

A module that moves by a rate parameter may hold: it draws while the rate runs, and holds at 0.

### Resting and cutting

A module whose picture is sometimes exactly one of its inputs can say when, and the host then runs no
pass for it on those frames: what reads it reads that input's wire.

- **An Effect's neutral values**: `"rests": {"brightness": 0, "contrast": 1, "invert": false,
  "channel_swap": "rgb"}` (Color's, in part). While every parameter named is at its value, the Effect
  is at rest, at any Mix. Name every parameter that changes the picture: a float, a toggle or a choice.
  A field-driven float is fine here: while something is wired into it, the module draws. A rate's neutral value is 0, and it
  counts only while both its speed and its position are 0. A rate that has moved and then stopped isn't neutral, so the module
  goes on drawing. Leave out what changes nothing while the others are neutral, such as a tint's
  colors while its amount is 0, or a rate that only moves an effect whose amount is 0. **Each neutral value must also be the
  parameter's default** (`tests/test_lumensynth_neutral_rest.py` checks). So this suits a module that does nothing until it is
  touched. One that shows its effect as soon as it is added has no `rests`.
- **A module that cuts**: `"cuts": true` on the Mixer, whose inputs' `unread` already say which side is
  out of the picture at each end of the crossfade. A condition adds what else must hold:
  the Compositor cuts to its one showing layer only at `{"parameter": "opacity", "at": 1}` and in a
  mode that leaves a layer on nothing as it is. A per-port parameter is the remaining input's own.

Both are a promise about your shader: **on those frames it must write the input's texel as it came,
bit for bit.** Arithmetic that only comes out equal on paper doesn't: a color taken to sRGB and
back, an alpha divided out and multiplied in again, or a resample at the pixel's own center all land
a rounding away. So return early, before any of it:

```glsl
vec4 v = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
if (neutral()) { picture = v; return; }     // the manifest's "rests", value for value
```

The host decides each frame from the values your pass would see (`_neutral` in `graph.py`), and keeps drawing
where the picture wouldn't be the input: at Half size, on another kind than a picture, with a field
wired to a neutral value, on a feedback wire, and (an Effect) while another of its outputs is read.
Neither is for a module with a memory (a history, or a pass that reads its own target), and a module
that cuts has one output. Test it as `tests/test_lumensynth_neutral_rest.py` and
`tests/test_lumensynth_cuts.py` do: your pass, drawn where the host would pass the input on, gives
the input back bit for bit, and each parameter moved off its neutral value draws again on that frame.

### Bypass and Half size

The host adds both to every module that draws, except Outputs (`OUTPUT_SERVICES` in `manifest.py`). You don't write
anything, but check that your module looks right at Half size. It then draws at half the canvas's
width and height, and `resolution` and `gl_FragCoord` are in that smaller size. Lengths in frame
heights come out right. Lengths in px come out twice as large.

A module can't draw at Half size if it is a Router, has a growing output, or uses a service other than
`light`, `feedback`, `frame_step`, `delay` or `strobe` (`half_refusal` in `graph.py`). It then draws at full size and says why.

### Versions and old patches

A saved patch names the version of each module it was made with. It gets exactly that version when it
opens, and a new instance gets the newest (`Registry` in `manifest.py`). So a patch looks the same years later,
as long as nobody changes a version that has been released.

**Before your module's first release**, edit it in place at `0.1.0`.

**After that**, any change that makes an existing patch look different needs a new version. So does a
change to what can be wired in: Interference went to 0.2.0 when three parameters became
field-driven. To make one:

1. Copy the folder to `<id>_<x>_<y>_<z>`, named after the **old** version:
   `Copy-Item -Recurse lumensynth\modules\scanlines lumensynth\modules\scanlines_0_1_0`.
2. Leave the copy as it is. Only add a comment at the top of its shader that says it is kept
   unchanged for old patches, and what the new version changed
   (`lumensynth/modules/interference_0_2_0/interference.frag`).
3. Raise `version` in the original folder, and make your change there.
4. Test that a patch pinned to the old version still draws as it did
   (`test_a_patch_pinned_to_an_older_module_version_renders_as_it_did` in
   `tests/test_lumensynth_patches.py`).
5. Look for the old version's number: some tests, bundled patches and
   `VERSIONS` in `physics_groups.py` name one.

The host reads the id and version from the manifest. The folder's name is only for people.

**No new version is needed** for a faster shader that draws the same, a better tip, or a performance
mark. Additions that change nothing until they are used have been done both ways. Pattern's follow
spin, the Mixer's later blend modes and Feedback's Invert and Contrast were added in place, and
Interference's Reflected got 0.3.0. A new version is safer for a module people already have. An older
copy of the app then refuses the patch and says to update (`NewerModule` in `manifest.py`). Without one, it opens
the patch, puts the setting it doesn't know back to its default, and loses it on the next save
(`lumensynth/params.py`).

Two more things keep old patches working:

- To rename a parameter, use `renamed`. For a choice, use `renamed_choices`. Never reuse an old name.
- Old versions use the shared files in `shaders/` too. If you change what one of those draws, put a
  copy of the old file in each kept version's folder, where it is found first (`_include` in `manifest.py`).

### Style

- Start each shader with a comment that says what it draws, how, in which units, and what happens
  unplugged. `lumensynth/modules/twirl/twirl.frag` is a good model.
- Take names from [GLOSSARY.md](../GLOSSARY.md), for parameters too. Some words already mean something else in the app: a **warp**
  is a Viewport Out's mesh and a **fringe** is one cycle of a pattern. If another module has the same control, use its name.
- Write tips for a performer: what they will see, and what the ends of the range do.
- In Python, import one name per line. Ruff checks it.
- Write issue numbers as `#N` for this repo, and `scoobiekw/MagicMoireStudio#N` for the old one.
- If you adapt someone's work, credit it in the shader's comment, as `thin_film.frag` does. If its
  license asks for a notice, add that to [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), which
  goes out with every build. The app is GPL version 3, so the license must allow that.

### Other kinds of module

You may not need a module at all. The host also runs shaders and plugins from its **Shaders folder**.
They get ports, parameters, OSC and TouchOSC like any other, and **File > Shader manager** lists them.

| | A module in this repo | An ISF or Shadertoy shader |
|---|---|---|
| Where | `lumensynth/modules/`, through a pull request | the Shaders folder, on your own computer ([ADR 0005](adr/0005-shaders-live-in-the-settings-folder.md)) |
| Described by | `manifest.json` | what the shader declares: ISF's `INPUTS`, Shadertoy's channels |
| Id | yours | `isf_<name>` or `shadertoy_<name>` |
| Version | you raise it | worked out from its text |
| In a patch | named, with its version | carried whole, so it opens anywhere |
| Color | linear light | sRGB, as those shaders expect |
| Fields | any kind in or out, and field-driven parameters | pictures only |
| Holds still | yes, by the rules above | no |
| Half size | yes, by the rules above | yes: its passes and buffers are half size too, and it sees that size as its resolution |

Start with an ISF shader to try an idea, or for a look of your own. Write a module when it should ship
with the app, work with fields, or be as cheap as it can. `lumensynth/shader_sources.py` says how a
shader becomes a module.

- **FFGL plugins** (Windows) are compiled plugins, such as Resolume's. See
  `lumensynth/ffgl_sources.py`.
- **MilkDrop presets** are drawn by the host itself. See `lumensynth/milkdrop_sources.py` and
  [ADR 0006](adr/0006-milkdrop-presets-rendered-natively.md).

Decisions worth knowing before you go deeper:

- [ADR 0001](adr/0001-media-server-is-a-view-of-the-patch.md): layers are a Compositor module.
- [ADR 0002](adr/0002-transport-beside-host-time-and-master-clock.md): what `time` means.
- [ADR 0013](adr/0013-compiled-programs-are-kept-across-edits.md) and
  [ADR 0017](adr/0017-a-live-edit-lands-over-two-frames.md): when shaders compile, and why edits
  don't drop frames.

## Pull request checklist

The module:

- [ ] `lumensynth/modules/<id>/` has a manifest and its shaders, and each shader starts with a comment.
- [ ] Every parameter has a tip, a unit where it has one, and a range that is useful from end to end.
- [ ] A few parameters have `"perform": true`.
- [ ] +y is down, positive angles turn clockwise, and lengths don't depend on the canvas's size.
- [ ] It looks right unplugged, with a transparent picture, at Half size and on a canvas that isn't 16:9.
- [ ] It holds when nothing moves, or there is a reason it can't.
- [ ] If it changes a released module, the old version is kept in a folder of its own.

Tests:

- [ ] `tests/test_lumensynth_<id>.py` checks what the module promises, on a canvas that isn't square.
- [ ] The lists in `test_lumensynth_hold.py` and `test_lumensynth_mix.py`, and `choice_order.json`,
      are up to date.
- [ ] `python -m ruff check .` and the full test suite pass.

Docs:

- [ ] [GLOSSARY.md](../GLOSSARY.md) has an entry for the module, and for any new word it brings.
- [ ] The Mix entry in GLOSSARY.md lists it, if it is an Effect with Mix.
- [ ] The list of modules at the top of [README.md](../README.md) has it.
- [ ] If it ships with a patch: the patch in `patches/` with its name, description and category, a
      guide in `docs/patches/`, and both README files
      (`tests/test_lumensynth_patch_guides.py` checks).
- [ ] Any code from elsewhere is credited.

The pull request:

- [ ] It shows a screenshot of the module working.
- [ ] It says what you tested, and links the issue it closes.
