# Coding standards (for review)

Ruff and pytest enforce the mechanical rules. These are the judgement calls.

One of the mechanical ones: imports are one name per line (`from . import a` then `from . import b`, never `from . import a, b`), sorted, which ruff enforces (`python -m ruff check --fix .` rewrites them). Many sessions add modules in parallel, and two branches that each add a name to one shared import line conflict, where two added lines merge cleanly.

## Renderers agree with Magic Moire Studio

The Pattern module (`lumensynth/modules/pattern/`) draws Magic Moire Studio's patterns by including `shaders/MoireField.glsl`, and sizes everything by the canvas's long side; the Mixer (`lumensynth/modules/mixer/`) blends two pictures with that file's `blendLayers()`. Magic Moire Studio's other renderers (NumPy in `reference/moire_studio.py` and `reference/blend.py`, its live output, its WebGL preview, and the Resolume plugins in `resolume/`) must agree with that file, and so must these two: `tests/test_lumensynth_host.py` checks Pattern against `moire_studio.py`'s frames and `tests/test_lumensynth_mixer.py` checks the Mixer against `blend.py`'s `blend_np()`. Magic Moire Studio was folded in (#561), so a pattern or blending change is made here, in `MoireField.glsl`, `reference/moire_studio.py` and `reference/blend.py` together (`reference/blend.py`'s docstring says what else to update), and the tests above, `tests/test_moire_studio_blend_shader.py` and `tests/test_resolume_*.py` check they still agree. The shared contract: +x moves right, +y moves down, a positive angle turns clockwise, and the pattern centre sits at the frame centre plus the offset.

## Python owns shared values

Ranges, choices and labels that the page also uses are defined once in Python (the modules' manifests and the host) and reach `lumensynth/page.html` through the app's HTTP API. The page reads them from `CFG` rather than keeping its own copy.

## What owns a setting enforces it

An object that keeps a setting also applies it, and everything else sees only the result: it never reads the setting to work the result out again. A Matrix router keeps its Filter, so the Matrix says what each output offers and refuses the rest (`offered` and `offers` in `lumensynth/matrix.py`); a panel draws the list it is sent. (The Filter used to be a list the Matrix kept and two panels each applied, so everything else still routed what it left out: #941.) How a result looks stays with what draws it: how many buttons fit, or which Sources get a row of their own, is the panel's, not the Matrix's.

## Tests at the seams

Tests drive the public seams: a module and the graph through the headless `Host`, the app through its real HTTP API, the page and the web controller in a real browser (`tools/page_probe.py`, `tests/controller_browser.py`), the window through `--self-test`, and a device through a fake that behaves as the real one was measured to (`tests/visca_fake.py`). Each test file's docstring says what it covers. Expected values come from the spec or a worked example, not from re-running the code's own maths.

A test of a general rule also runs it on a case the bundled patches don't have (a document, a tree or a patch made up for it), so it tests the rule, not the Performance instrument's shape. A reader of something generated (`layout_tree.from_tree`) has a test that everything generated is read, with what isn't yet named in a list (`unread` and `NOT_READ_YET` in `tests/test_lumensynth_controller_layout.py`).

A browser test of the web controller's page takes its skip mark, its waits and its drags from `tests/controller_browser.py`.

The page shows its own changes at once, and a poll read before one landed still says how it was. So a part of the page that shows a change before the app has said it sends the change through a `hostWord()` (`lumensynth/page/poll.js`) and takes a poll's word only while that is `fresh()`. `tests/late.py` runs the page's tests with every poll and edit held back, which shows what doesn't wait.

## Old saved data keeps loading

Patches, module presets, Looks and OSC addresses outlive releases. A renamed module or setting still loads in its old form (a patch's `spout_out` or `syphon_out` opens as Video Out: `RENAMED` in `lumensynth/manifest.py`), and TouchOSC layouts built for an older version keep working.

## Setting up never changes playing

Python runs one thread at a time, so work of more than a few milliseconds on another thread holds the frames up, even with no lock held. Run it as a job (`background.job(host, "what it does, in words")`) and call `give_way()` between its steps, holding no lock the frame thread takes: it then waits for each frame, and the frame log names it when a frame is late. In a listing that holds `Host.lock`, call `Host.breathe()` instead.

The frame thread starts a thread with `thread_start.start_soon(thread)`, never `thread.start()`, which waits until the new one runs: up to 15.6 ms on a busy computer.

What makes setting up quicker or richer (the layout editor, a dialog, a preview) is kept to whoever is setting up. A controller that only plays, an Output and the frame loop get what they got before, unless the change is meant for them and says so. (A partial redraw made for the layout editor also went to tablets that were playing, where a new fader then showed its saved value, not the live one: #828.)

## Issue references name their repo

Issues here were renumbered when they moved from scoobiekw/MagicMoireStudio (2026-12-08; `docs/ISSUE_MAP.md`). In code comments, docs and commit messages, a bare `#N` means an issue or PR in this repo; one in Magic Moire Studio is written `scoobiekw/MagicMoireStudio#N`. Older bare `#N` from before the split are Magic Moire Studio's: rewrite one to its new number when you touch the line.

## A named visual reference is the spec

When a task names a reference for how something looks or where it goes (the TouchOSC rig, a layout, a screenshot), the PR shows the result beside that reference, screenshot to screenshot, and they match.
