# Magic Moire Studio

- **Renderers**: pattern geometry (offsets, rotation, canvas size, blending, the patterns themselves) is drawn by several renderers that must agree, including the Resolume plugin in `resolume/`. Read the `blend.py` docstring before touching any of them.
- **Issues** live on GitHub: `gh issue view <n>`. `.scratch/` holds an old local draft, not the tracker.
- **Checks**: `python -m ruff check .` and `python -m pytest` (CI runs both on Windows).
- **Running it**: `python dev_server.py` serves this checkout on port 8795 with throwaway settings. `.claude/launch.json` runs it with `.venv/Scripts/python.exe` (Windows); set that up once with `python -m venv .venv` then `.venv\Scripts\python.exe -m pip install numpy pillow moderngl glcontext glfw SpoutGL pytest ruff`.
- **Releasing**: see "Releasing" in README.md; the Mac apps are built by `.github/workflows/mac-release.yml`.
- **Review standards**: CODING_STANDARDS.md.
