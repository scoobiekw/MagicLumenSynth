# Magic Moire Studio

- **Renderers**: pattern geometry (offsets, rotation, canvas size, blending, the patterns themselves) is drawn by several renderers that must agree, including the Resolume plugin in `resolume/`. Read the `blend.py` docstring before touching any of them.
- **Issues** live on GitHub: `gh issue view <n>`. `.scratch/` holds an old local draft, not the tracker.
- **Checks**: `python -m ruff check .` and `python -m pytest` (CI runs both on Windows).
- **Running it**: `python dev_server.py` serves this checkout on port 8795 with throwaway settings. `.claude/launch.json` runs it with `.venv/Scripts/python.exe` (Windows); set that up once with Python 3.12: `py -3.12 -m venv .venv` then `.venv\Scripts\python.exe -m pip install numpy pillow moderngl glcontext glfw SpoutGL cyndilib opencv-python-headless cv2-enumerate-cameras pywebview pytest ruff`.
- **App window** (pywebview, `app_window.py`): `--self-test` opens it, checks the page started, and exits 0/1/2 with `self-test.json` in the settings folder. To look at it, start your own copy (throwaway `MOIRE_CONFIG_DIR`) and capture it with `tools/window_shot.ps1 -ProcessId <its pid>`, never the screen: the user's own copy shares the title.
- **Releasing**: `release.ps1 -Version X -Notes notes.md` (try `-DryRun` first). It waits for CI, builds, self-tests and publishes; see "Releasing" in README.md.
- **Review standards**: CODING_STANDARDS.md.
