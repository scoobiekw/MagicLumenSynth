# MagicLumenSynth

- **Magic Moire Studio** (scoobiekw/MagicMoireStudio) was folded in on 2026-12-15 (#561) and is no longer maintained: `shaders/MoireField.glsl` and the Resolume plugins (`resolume/`) are this repo's own, and `reference/` holds its Python app as the tests' reference renderer, which the app never imports.
- **Issues** live on GitHub: `gh issue view <n>`. A `#N` in code, docs or commits from before the split (2026-12-08) means scoobiekw/MagicMoireStudio#N; `docs/ISSUE_MAP.md` gives its number here.
- **Checks**: `python -m ruff check .` and `python -m pytest` (the full suite with `-n 8 -m "not timing"` (pytest-xdist, in requirements/dev.txt) takes about 2½ minutes, plus `-m timing` alone after it, about 30 s, as CI runs them; CI runs on Windows, on a self-hosted runner on the maintainer's PC, and Linux with Mesa's software GL; macOS only by hand, `gh workflow run host-macos.yml`, since a Mac tester checks Mac builds; a pull request from a fork never runs on the self-hosted runner). Known flaky tests are issues labelled `flaky`: when one of those fails, rerun the job (`gh run rerun <id> --failed`). Run `/code-review` on a branch before opening its PR. "Merge when green": `python tools/merge_when_green.py --pr <n>` (`--help`; never `gh pr merge --auto`, which merges at once here); several PRs in order: `tools/merge_queue.py`; why a run failed, even mid-run: `tools/ci_failures.py --pr <n>` or `--run <id>`.
- **Running it**: `python -m lumensynth` (window), `--browser`, `--no-window`, `--headless`, `--out frame.png`; `--help` for the rest. Start your own copy with `tools/own_copy.ps1`: throwaway settings, so the user's settings and current patch are never touched, and ports of its own, since the user's copy holds the defaults. Stop it with `tools/own_copy.ps1 -Stop <pid it printed>`, which stops its child processes too and refuses any process that isn't one of its copies; `Stop-Process` alone can leave the app running with its ports. How fast the page draws a patch: `tools/page_profile.py` (`--help`). Set up a venv once with Python 3.12: `py -3.12 -m venv .venv` then `.venv\Scripts\python.exe -m pip install -r requirements\app-windows.txt -r requirements\dev.txt`. Packages are listed only in `requirements/`; a package a build bundles needs its section in THIRD_PARTY_NOTICES.md (a test checks).
- **App window** (pywebview, `lumensynth/window.py`): `--self-test` opens it, checks the page started and its preview gets frames, and exits 0/1/2 with `self-test.json` in the settings folder. To look at it, start your own copy (`tools/own_copy.ps1 -Window`) and capture it with `tools/window_shot.ps1 -ProcessId <its pid> -Out <file.png>`, never the screen: the user's own copy shares the title. When a task names a reference for how something looks or where it goes (the TouchOSC rig, a layout, a screenshot), that reference is the spec: read it first, repeat it in any brief, and before calling the work done compare the result with it side by side by screenshot (`tools/window_shot.ps1` for the window, screenshots in TouchOSC for layouts).
- **Other sessions** often work in this repo at the same time: do your work in a `git worktree` of your own, so a branch switch in the shared checkout never lands under you. The Windows CI runner is this PC too: before heavy local load (CPU burners, several full suites at once), check that it's idle with `gh api repos/scoobiekw/MagicLumenSynth/actions/runners -q '.runners[].busy'`.
- **Merge owner**: the session that will watch or merge a PR claims it first, commenting `merging: <your session name>` on it before watching or merging. A PR carrying another session's claim is that session's: send it your request, or, once that session has ended, post your own claim and carry on.
- **Implementing a ticket** (`/implement`, "start on #N"): offer it as a new session, one ticket per session, so each build starts in a clean context; build it here only when the user chooses to.
- **Merging several PRs**: `python tools/merge_order.py` trial-merges the open PRs with `origin/main` and with each other, names the files that conflict and suggests an order, so each conflict is fixed once. It merges nothing.
- **Archiving sessions**: archive a session you started once it is no longer needed: its PR is merged or closed (or it ended with nothing to land), it isn't working, nothing in it waits on the user, and no planned release still waits on its work. Check first that its branch is merged or pushed, so no work is lost. Archive, never delete; leave alone sessions the user started and the session that started you. Say in one line which sessions you archived.
- **Releasing**: `release.ps1 -Version X -Notes notes.md -MacOS checked|unchecked` (try `-DryRun` first). It waits for CI, builds, self-tests and publishes; see "Building and releasing" in README.md.
- **Review standards**: CODING_STANDARDS.md. **Vocabulary**: GLOSSARY.md.

## Agent skills

### Issue tracker

GitHub Issues in scoobiekw/MagicLumenSynth, via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
