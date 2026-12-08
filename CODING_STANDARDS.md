# Coding standards (for review)

Ruff and pytest enforce the mechanical rules. These are the judgement calls.

## Renderers agree

One geometry, six renderers: NumPy in `moire_studio.py` (renders, PNG frames), the GLSL shader in `blend.py`, the live output in `live_output.py`, the WebGL preview in `index.html`, the Resolume plugins' procedural patterns in `shaders/MoireField.glsl` (patterns, geometry, and the blending the Moire Pattern effect shares with the app), and MagicLumenSynth's Pattern module (`lumensynth/modules/pattern/`, which includes that file unchanged and sizes everything by the canvas's long side) and its Mixer (`lumensynth/modules/mixer/`, which blends two pictures with that file's `blendLayers()`). The Moire Synth plugin's mixes, render styles, palettes and rates go beyond the app and live only in the plugin. A change to offsets, rotation, canvas size, pattern scale or blending updates every one of them, so the preview, the live output and the renders still match pixel for pixel. The shared contract: +x moves right, +y moves down, a positive angle turns clockwise, and the pattern centre sits at the frame centre plus the offset (`tests/test_api.py` checks it at the PNG seam).

## Python owns shared values

Ranges, choices, codec rounding and labels that the page also uses are defined once in Python and reach `index.html` through `/api/config`. The page reads them from `CFG` rather than keeping its own copy.

## Tests at the seams

Tests drive the public seams: the real HTTP server (`tests/test_api.py`), `OscControl.handle` (`tests/test_osc.py`), OSC feedback over UDP (`tests/test_osc_feedback.py`), the preset store (`tests/test_presets.py`) and MagicLumenSynth's headless `Host` (`tests/test_lumensynth_host.py`, `tests/test_lumensynth_interference.py`, its graph and GPU check in `tests/test_lumensynth_graph.py`, Interference's Light and the Stage white in `tests/test_lumensynth_light.py`, its control path in `tests/test_lumensynth_params.py`, its Triggers in `tests/test_lumensynth_triggers.py`, its modulators (LFOs) in `tests/test_lumensynth_modulators.py`, its Mixer against `blend.py` in `tests/test_lumensynth_mixer.py`, the Router in `tests/test_lumensynth_router.py`, its master clock in `tests/test_lumensynth_clock.py`, its network clock sources over OSC in `tests/test_lumensynth_network_clock.py` and its MIDI clock sources in `tests/test_lumensynth_midi.py` and MIDI learn in `tests/test_lumensynth_midi_learn.py` and MIDI feedback in `tests/test_lumensynth_midi_feedback.py`, its OSC and feedback over UDP in `tests/test_lumensynth_osc.py`, patches and its settings folder in `tests/test_lumensynth_patches.py`, Presets in `tests/test_lumensynth_presets.py`, Looks in `tests/test_lumensynth_looks.py`, what runs (idle chains) in `tests/test_lumensynth_idle.py`, live edits in `tests/test_lumensynth_edits.py`, its Outputs and live run in `tests/test_lumensynth_outputs.py`), MagicLumenSynth's app through its real HTTP API (`tests/test_lumensynth_app.py`) and its window through `--self-test` (`tests/test_lumensynth_window.py`) and its update check through `updater.check`, with a stand-in for GitHub (`tests/test_lumensynth_updater.py`). Expected values come from the spec or a worked example, not from re-running the code's own maths.

## Old saved data keeps loading

Presets, exported preset files and OSC addresses outlive releases. A renamed or split setting still accepts its old form (e.g. `size` sets a square `width` x `height`), and TouchOSC layouts built for an older version keep working.
