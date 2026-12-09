# MagicLumenSynth

- **Shared with Magic Moire Studio**: the Pattern and Mixer modules include `shaders/MoireField.glsl` from the `vendor/MagicMoireStudio` submodule (scoobiekw/MagicMoireStudio), unchanged; the tests compare them with its `moire_studio.py` and `blend.py`. Never edit files under `vendor/`: change them in Magic Moire Studio, then move the submodule to that commit (README, "Getting the code"). Clone with `--recurse-submodules`, or run `git submodule update --init`.
- **Issues** live on GitHub: `gh issue view <n>`. A `#N` in code, docs or commits from before the split (2026-12-08) means scoobiekw/MagicMoireStudio#N; `docs/ISSUE_MAP.md` gives its number here.
- **Checks**: `python -m ruff check .` and `python -m pytest` (CI runs them on Windows, on a self-hosted runner on the maintainer's PC, and Linux with Mesa's software GL; macOS only by hand, `gh workflow run host-macos.yml`, since its minutes cost about six times as much).
- **Running it**: `python -m lumensynth` (window), `--browser`, `--no-window`, `--headless`, `--out frame.png`; `--help` for the rest. Use a throwaway `LUMENSYNTH_CONFIG_DIR` so the user's settings and current patch are never touched. Set up a venv once with Python 3.12: `py -3.12 -m venv .venv` then `.venv\Scripts\python.exe -m pip install numpy pillow "moderngl<6" glcontext SpoutGL cyndilib opencv-python-headless cv2-enumerate-cameras pywebview python-rtmidi pyyaml pytest ruff "LinkPython-extern==1.3.0"`.
- **App window** (pywebview, `lumensynth/window.py`): `--self-test` opens it, checks the page started and its preview gets frames, and exits 0/1/2 with `self-test.json` in the settings folder. To look at it, start your own copy (throwaway `LUMENSYNTH_CONFIG_DIR`) and capture it with `tools/window_shot.ps1 -ProcessId <its pid>`, never the screen: the user's own copy shares the title.
- **Releasing**: `release.ps1 -Version X -Notes notes.md -MacOS checked|unchecked` (try `-DryRun` first). It waits for CI, builds, self-tests and publishes; see "Building and releasing" in README.md.
- **Review standards**: CODING_STANDARDS.md. **Vocabulary**: GLOSSARY.md.

## Agent skills

### Issue tracker

GitHub Issues in scoobiekw/MagicLumenSynth, via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
