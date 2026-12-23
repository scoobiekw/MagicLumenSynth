# Magic Moire Studio, as the tests' reference

Magic Moire Studio's Python app, folded in from scoobiekw/MagicMoireStudio at
0469b47ec1ae4607e2ecf29c792ecec236390b95 (2026-12-15, #561). Magic Moire Studio is no longer
maintained; this copy is here for the tests:

- `moire_studio.py` and `blend.py` draw the patterns and blend them in NumPy: the tests compare the
  Pattern, Mixer and Compositor modules, and the Resolume plugins (`resolume/`), with them.
- `app_state.py` is its saved state; the rest (`osc_*.py`, `presets.py`, `updater.py`,
  `app_window.py`, `live_output.py`, `index.html`) is what `moire_studio.py` needs to start, so
  `tests/test_lumensynth_app.py` can run it beside MagicLumenSynth on the same HTTP port.

One file here is not Magic Moire Studio's: `flare_ghosts.py` is the Flare module's reference
(#800, for #804): four published lens designs, their flare ghosts by first-order matrices and by
an exact ray trace, and a light's flare drawn from them. `tools/flare_lenses.py` writes
`shaders/FlareLenses.glsl` from it, and `docs/research/flare-ghosts.md` is the write-up.

`tests/conftest.py` puts this folder on `sys.path`. MagicLumenSynth itself never imports it
(`tests/test_lumensynth_host.py` checks), and the builds leave it out. The patterns' GLSL is
`shaders/MoireField.glsl`: a pattern or blending change goes in both (CODING_STANDARDS.md,
"Renderers agree with Magic Moire Studio").
