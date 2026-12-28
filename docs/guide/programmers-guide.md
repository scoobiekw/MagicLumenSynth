# Programmer's Guide

For anyone changing the app, or adding to it. To make a module, read this page as far as
[the rules](#rules-that-arent-obvious), then follow [Writing a module](../writing-a-module.md).

## Set up

You need Python 3.12 and a graphics driver with OpenGL 3.3. On Windows:

```powershell
git clone https://github.com/scoobiekw/MagicLumenSynth.git
cd MagicLumenSynth
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements\app-windows.txt -r requirements\dev.txt
.venv\Scripts\python.exe -m lumensynth
```

On a Mac, use `requirements/app-macos.txt`.

If you also use the app for real, start your development copy with `tools/own_copy.ps1`. It has its own settings and ports, so it
never touches your patches. Its first lines say how to stop it.

## How the app fits together

One thread draws the frames and owns OpenGL. Everything else talks to it.

```text
 OSC, MIDI, DMX, web controller, the page
                  │  control messages and edits
                  ▼
   Host (host.py): the patch, its parameters, the clock
                  │  each frame
                  ▼
   Graph (graph.py): decides what runs, then draws it
                  │
                  ▼
   Outputs, Viewers, thumbnails
```

| Part | Files in `lumensynth/` |
|---|---|
| Start, and wire it all together | `__main__.py`, `app.py`, `live.py` |
| The running patch, and every control address | `host.py`, `params.py`, `modulators.py` |
| Drawing | `graph.py`, `programs.py`, `on_air.py`, `prelude.py` |
| Modules | `manifest.py`, `modules/` |
| Editing the patch live | `edits.py`, `graph_history.py`, `groups.py`, `swap.py` |
| Control from outside | `osc.py`, `oscquery.py`, `midi.py`, `midimap.py`, `dmx.py`, `web_controller.py` |
| Now playing, and its read-only page | `now_playing.py`, `now_playing_page.py` |
| The TouchOSC layout | `touchosc_export.py`, `touchosc_serve.py` |
| The window's page | `page.html`, `page/`, `window.py` |
| Pictures in and out | `receives.py`, `sends.py`, `media.py`, `mapping.py`, `projectors.py` |

Each file starts with a docstring that says what it does and why. Read that first.

### The ideas behind it

- **Every control goes one way.** OSC, MIDI and the page all send the same messages to `Host.apply_control_message`. A new input
  should too: it then gets clamping, undo, feedback and the OSC monitor for nothing.
- **The frame thread never waits.** Network, disk and devices have threads of their own.
- **A module is data.** It is a manifest and shaders, with no Python. The page, OSC and TouchOSC build themselves from the manifest.
- **Python owns the shared values.** Ranges, choices and labels are defined once, and the page asks for them.
- **An edit lands between frames.** Shaders compile off to the side first, so a live edit doesn't drop a frame.

The [decision records](../adr/) say why the large choices were made. Read the ones about your area before you change it.

## Rules that aren't obvious

These have caught people out.

**Versions and patches**

- **When to raise a module's version.** Raise it when a patch made with the old version would look different, or when what can be
  wired in changes. A faster shader or a better tip doesn't need it.
  [Versions and old patches](../writing-a-module.md#versions-and-old-patches) has the steps.
- **When you add a setting, raise the version too.** Otherwise an older app opens the patch without a word, uses the default, and
  loses the setting when it saves. With a new version, it refuses the patch and says to update. Some earlier additions were made in
  place, so the code shows both.

**Manifests**

- **A misspelled key is ignored.** Nothing warns you. If a key seems to do nothing, check its spelling against
  [the manifest's keys](../writing-a-module.md#the-manifest).
- **`rests` looks at the parameter, not at a field wired into it.** An effect whose resting parameter has a field wired in still
  rests while the slider is at the low end.
- **Lengths have two scales.** Pattern measures in the canvas's long side; Twirl and Thin film measure in frame heights. Say which
  one yours uses in the tip.
- **Angles are written both `"deg"` and `"°"`.** They mean the same thing.

**Shared shader code**

A module's shader can include these files from `shaders/`. Changing one changes every module that uses it, old versions too.

| File | Has |
|---|---|
| `MoireField.glsl` | The 17 patterns, and the first six blend modes |
| `LumenMask.glsl`, `LumenBlend.glsl`, `LumenReveal.glsl` | The other blend modes |
| `LumenLight.glsl` | A Light's spectrum, and colors outside the display's range |
| `LumenKey.glsl` | How Key and Tracker match a color |
| `LumenSource.glsl` | Placing a received picture on the canvas |
| `LumenPaint.glsl` | Edges' Paint and Watercolor's Painted wash: the edge flow and the anisotropic Kuwahara filter |
| `LumenNoise.glsl` | Thin film's and Noise field's flow noise: gradient noise whose gradients turn, so it loops, and the stir along its curl |

**Tests and credits**

- **A new module goes in several lists.** The hold and mix tests, and `choice_order.json`, each name every module they cover.
  [The checklist](../writing-a-module.md#pull-request-checklist) has them all.
- **Credit GLSL you adapted** in a comment at the top of the shader. If its license asks for a notice, add that to
  [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md). The tests check packages there, but can't check shaders.

## Test

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m pytest -n 8 -m "not timing"
.venv\Scripts\python.exe -m pytest -m timing
```

Run the timing tests alone, after the others: they measure speed. Tests that need a device, or a library you don't have, skip.

Test what a person or another program can see: a rendered frame, an OSC message, an HTTP answer. Take the expected value from the
spec or a worked example, not from the code's own sums. [CODING_STANDARDS.md](../../CODING_STANDARDS.md) has the rest.

## Send a change

1. Open or find [an issue](https://github.com/scoobiekw/MagicLumenSynth/issues), so the idea can be discussed first.
2. Work on a branch, and keep to one subject.
3. Use the words in the [glossary](../../GLOSSARY.md), in code and on screen.
4. Run the checks above.
5. Open a pull request that says what changed and what you tested. Show a screenshot if it can be seen.

The app is under the GNU GPL, version 3, and so is anything you add to it.

## These docs

The guides are Markdown in `docs/guide/`. Build the site with:

```powershell
.venv\Scripts\python.exe tools\build_docs.py
```

Then open `build/docs/index.html`. The build stops at a broken link. The lists in the [API reference](api.md) are made from the code:
to change one, change the docstring, tip or option it comes from. To add a page, add its file to `PAGES` in `tools/build_docs.py`.

Each full release publishes its own docs, through the workflow in `.github/workflows/publish-docs.yml`. Only the maintainer can
run it by hand.

## Release

Only the maintainer releases. [Building and releasing](../../README.md#building-and-releasing) in the README describes it.
