"""Which release workflows build on a release (scoobiekw/MagicMoireStudio#60).

MagicLumenSynth's releases are tagged magiclumensynth-v*; the repo once held Magic Moire Studio too
(tags v*), so a release tagged otherwise builds nothing.
Each workflow is read as GitHub does: its `on:` triggers, then each job's `if:` evaluated against
the release event (the expressions here use only ==, !=, ||, && and startsWith).
"""
import glob
import json
import os
import re
from types import SimpleNamespace

import pytest

yaml = pytest.importorskip("yaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")


def _load(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
        wf = yaml.safe_load(f)
    wf["on"] = wf.pop(True, wf.get("on"))             # YAML 1.1 reads the key `on` as true
    return wf


def _evaluate(expression, github, inputs=None, needs=None):
    """A job's or step's `if:` as GitHub evaluates it, for the operators these workflows use."""
    expr = expression.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    expr = expr.replace("||", " or ").replace("&&", " and ")
    expr = re.sub(r"!(?!=)", " not ", expr)
    return bool(eval(expr, {"__builtins__": {}},
                     {"github": github, "inputs": inputs or SimpleNamespace(ref=""), "needs": needs,
                      "startsWith": lambda s, p: str(s).lower().startswith(p.lower())}))


def _jobs_on_release(name, tag, prerelease=False):
    """The jobs of workflow `name` that run when a release tagged `tag` is published."""
    wf = _load(name)
    on = wf["on"]
    if "release" not in on or "published" not in on["release"]["types"]:
        return []
    github = SimpleNamespace(event_name="release",
                             event=SimpleNamespace(release=SimpleNamespace(tag_name=tag, prerelease=prerelease)))
    return [job for job, spec in wf["jobs"].items() if _evaluate(spec.get("if", "true"), github)]


HOST = ["host-release.yml", "publish-docs.yml"]


@pytest.mark.parametrize("name", HOST)
def test_host_workflow_builds_magiclumensynth_releases_only(name):
    assert _jobs_on_release(name, "magiclumensynth-v0.1.0")
    assert _jobs_on_release(name, "v1.6.0") == []


def test_a_prerelease_publishes_no_docs():
    assert _jobs_on_release("publish-docs.yml", "magiclumensynth-v0.4.0", prerelease=True) == []


def test_every_release_workflow_is_tested_here():
    """A new workflow that builds on releases has to be tested here."""
    on_release = sorted(n for n in os.listdir(WORKFLOWS) if n.endswith(".yml")
                        and "release" in (_load(n)["on"] or {}))
    assert on_release == sorted(HOST)


def test_mac_build_says_why_it_uses_the_camera():
    """macOS denies or stops a bundled app that opens a camera (Camera In) unless its Info.plist has
    NSCameraUsageDescription. PyInstaller writes none, so the build adds it, signs the app again (the
    signature covers Info.plist), and the release workflow checks the built app has it."""
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    build = build[build.index("pyinstaller "):]                  # after the app is built
    usage = re.search(r'^CAMERA_USAGE="([^"]+)"', build, re.M)
    assert usage and "camera" in usage.group(1).lower()
    plist = build.index('plutil -replace NSCameraUsageDescription -string "$CAMERA_USAGE" "$APP/Contents/Info.plist"')
    sign = re.search(r'^codesign --force --deep --sign - "\$APP"(.*)$', build, re.M)
    assert sign and plist < sign.start()
    steps = [s.get("run", "") for job in _load("host-release.yml")["jobs"].values() for s in job["steps"]]
    assert any("plutil -extract NSCameraUsageDescription" in run for run in steps)


def test_mac_build_seals_the_app():
    """A downloaded app whose signature is broken is one macOS calls "damaged", with no way to open
    it (0.3.01's first Mac launch). syphon-python's wheel can't hold symlinks, so its Syphon.framework
    has files at its root and codesign can't seal it: the build lays the app's copy out with its
    symlinks before signing, and a seal that still fails stops the build and the release workflow,
    never just warns."""
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    build = build[build.index("pyinstaller "):]
    sign = re.search(r'^codesign --force --deep --sign - "\$APP"(.*)$', build, re.M)
    verify = re.search(r'^codesign --verify --deep --strict "\$APP"(.*)$', build, re.M)
    assert sign and verify and sign.start() < verify.start()
    assert "||" not in sign.group(1) and "||" not in verify.group(1)       # a failed seal stops the build
    assert build.index('ln -s A "$FW/Versions/Current"') < sign.start()
    steps = [s.get("run", "") for job in _load("host-release.yml")["jobs"].values() for s in job["steps"]]
    checks = [line for run in steps for line in run.splitlines() if "codesign --verify" in line]
    assert checks and all("||" not in line for line in checks)
    assert any("objc.loadBundle" in run and "Syphon.framework" in run for run in steps)


def test_mac_build_links_the_installed_ndi_runtime_and_carries_none():
    """NDI's SDK licence can't be combined with the GPL in one build: the Mac app collects cyndilib,
    points its modules at the NDI runtime installed on the Mac and leaves its copy out
    (tools/link_ndi_runtime_mac.sh, MagicLumenSynth#619), before the app is signed again; the release
    workflow checks no libndi is left and that cyndilib loads once a runtime is installed."""
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    assert "--collect-all cyndilib" in build and "--exclude-module cyndilib" not in build
    build = build[build.index("pyinstaller "):]
    assert build.index('tools/link_ndi_runtime_mac.sh "$APP"') < build.index('codesign --force --deep --sign - "$APP"')
    with open(os.path.join(ROOT, "tools", "link_ndi_runtime_mac.sh"), encoding="utf-8") as f:
        tool = f.read()
    assert 'NDI_LIB="/usr/local/lib/libndi.dylib"' in tool and "find \"$ROOT\" -name 'libndi*' -exec rm" in tool
    steps = [s.get("run", "") for job in _load("host-release.yml")["jobs"].values() for s in job["steps"]]
    assert any("find \"$APP\" -name 'libndi*'" in run and "link_ndi_runtime_mac.sh" in run for run in steps)
    assert "tools/link_ndi_runtime_mac.sh" in _load("host-release.yml")["on"]["pull_request"]["paths"]


def test_mac_build_says_why_it_listens_to_audio_inputs():
    """Audio in (MagicLumenSynth#123) opens an input device, which macOS treats as the microphone:
    without NSMicrophoneUsageDescription it stops a bundled app that does. Added beside the camera's,
    before the app is signed again, and checked on the built app."""
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    build = build[build.index("pyinstaller "):]
    usage = re.search(r'^MICROPHONE_USAGE="([^"]+)"', build, re.M)
    assert usage and "audio" in usage.group(1).lower()
    plist = build.index('plutil -replace NSMicrophoneUsageDescription -string "$MICROPHONE_USAGE" "$APP/Contents/Info.plist"')
    assert plist < build.index('codesign --force --deep --sign - "$APP"')
    steps = [s.get("run", "") for job in _load("host-release.yml")["jobs"].values() for s in job["steps"]]
    assert any("plutil -extract NSMicrophoneUsageDescription" in run for run in steps)


def test_both_builds_collect_sounddevice():
    """Audio in needs sounddevice and the PortAudio its wheel carries, in both builds."""
    for name in ("build_lumensynth.bat", "build_lumensynth_mac.sh"):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            assert "--collect-all sounddevice" in f.read(), name


def test_both_builds_carry_every_shared_shader_a_bundled_module_includes():
    """A built app finds shared includes only in its own shaders/ (prelude.SHADERS_DIRS): each one a
    bundled manifest includes, not in its module's folder, must be in both builds' --add-data."""
    shared = set()
    for path in glob.glob(os.path.join(ROOT, "lumensynth", "modules", "*", "manifest.json")):
        with open(path, encoding="utf-8") as f:
            passes = json.load(f).get("passes", [])
        shared |= {name for p in passes for name in p.get("include", [])
                   if not os.path.isfile(os.path.join(os.path.dirname(path), name))}
    assert "LumenMask.glsl" in shared
    for script, sep in (("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")):
        with open(os.path.join(ROOT, script), encoding="utf-8") as f:
            text = f.read()
        missing = [n for n in sorted(shared) if not re.search(rf'--add-data "[^"]*/{re.escape(n)}{sep}shaders"', text)]
        assert not missing, f"{script} doesn't carry {missing}"


def test_the_windows_build_collects_soundcard():
    """Audio from output devices (MagicLumenSynth#124) reads WASAPI loopback with soundcard, whose
    cffi declarations are data files (mediafoundation.py.h) the build must carry. Windows only."""
    with open(os.path.join(ROOT, "build_lumensynth.bat"), encoding="utf-8") as f:
        assert "--collect-all soundcard" in f.read()
    with open(os.path.join(ROOT, "requirements", "app-windows.txt"), encoding="utf-8") as f:
        assert any(line.split("#")[0].strip() == "soundcard" for line in f)


def _jobs_on_pull_request(name):
    """The jobs of workflow `name` that run on a pull request, with the workflow."""
    wf = _load(name)
    if "pull_request" not in (wf["on"] or {}):
        return wf, {}
    github = SimpleNamespace(event_name="pull_request", event=SimpleNamespace(release=SimpleNamespace(tag_name="")))
    return wf, {job: spec for job, spec in wf["jobs"].items() if _evaluate(spec.get("if", "true"), github)}


def _step_runs(spec, event_name, ref=""):
    """Whether a step with this spec runs on `event_name`, given the workflow input `ref`."""
    github = SimpleNamespace(event_name=event_name, event=SimpleNamespace(release=SimpleNamespace(tag_name="")))
    return _evaluate(str(spec.get("if", "true")), github, SimpleNamespace(ref=ref))


def test_a_pull_request_that_changes_the_mac_build_builds_the_mac_app():
    """MagicLumenSynth#229: a pull request that changes the Mac build gets the Mac jobs as its check.
    The paths are the files build_lumensynth_mac.sh and this workflow read besides lumensynth/."""
    wf, jobs = _jobs_on_pull_request("host-release.yml")
    assert list(jobs) == ["mac"]                                  # not the Windows job
    paths = wf["on"]["pull_request"]["paths"]
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    read = {"build_lumensynth_mac.sh", ".github/workflows/host-release.yml"}
    read |= set(re.findall(r"-r (requirements/\S+)", build))      # what it installs
    read |= set(re.findall(r"--icon (\S+)", build))
    # PyInstaller's entry point, a staging copy of the tree's (tools/compile_graph.py makes it)
    read |= {os.path.basename(p) for p in re.findall(r"^\s*(build/compiled/\w+\.py)\s*$", build, re.M)}
    read |= set(re.findall(r"^\s*python (tools/\S+\.py)", build, re.M))   # the tools it runs
    assert "requirements/app-macos.txt" in read and "lumensynth_app.py" in read
    assert "tools/compile_graph.py" in read
    assert read <= set(paths), sorted(read - set(paths))
    for path in paths:
        assert os.path.exists(os.path.join(ROOT, path)), path


def test_a_pull_request_never_uploads_to_a_release():
    """The pull-request check is a trial run: no step that runs on a pull request may upload. The
    upload still runs on a release, and not on a trial run started by hand with a ref."""
    _, jobs = _jobs_on_pull_request("host-release.yml")
    uploads = 0
    for spec in _load("host-release.yml")["jobs"].values():
        for step in spec["steps"]:
            run, uses = step.get("run", ""), step.get("uses", "")
            if "gh release" in run or "release" in uses.lower():
                uploads += 1
                assert not _step_runs(step, "pull_request")
                assert not _step_runs(step, "workflow_dispatch", ref="some-branch")
                assert _step_runs(step, "release")
                assert _step_runs(step, "workflow_dispatch")      # a tag alone: attach to it
    assert uploads == 1
    for spec in jobs.values():                                    # nor a step without an if
        for step in spec["steps"]:
            if "if" not in step:
                assert "gh release" not in step.get("run", "")


def test_a_forks_pull_request_reaches_no_secrets_or_self_hosted_runner():
    """A fork's pull_request gets a read-only token and no secrets; pull_request_target would run
    with the base repo's. The jobs run on GitHub's runners, never the self-hosted one."""
    wf, jobs = _jobs_on_pull_request("host-release.yml")
    assert "pull_request_target" not in wf["on"]
    with open(os.path.join(WORKFLOWS, "host-release.yml"), encoding="utf-8") as f:
        assert "secrets." not in f.read()
    for spec in jobs.values():
        matrix = spec.get("strategy", {}).get("matrix", {}).get("include")
        runners = [m["runner"] for m in matrix] if matrix else [spec["runs-on"]]
        assert runners and all(r.startswith("macos-") for r in runners), runners


def test_only_a_trial_run_keeps_the_mac_apps_and_only_ones_that_passed():
    steps = _load("host-release.yml")["jobs"]["mac"]["steps"]
    keep = next(s for s in steps if str(s.get("with", {}).get("name", "")).startswith("test-build-mac"))
    assert _step_runs(keep, "workflow_dispatch", ref="some-branch")
    assert not _step_runs(keep, "release") and not _step_runs(keep, "pull_request")
    names = [s.get("name", "") for s in steps]
    assert steps.index(keep) > names.index("Self-test the app window (the page starts, the preview gets frames)")


def test_a_test_build_is_started_by_hand_and_releases_nothing():
    wf = _load("test-build.yml")
    assert list(wf["on"]) == ["workflow_dispatch"]
    build = wf["jobs"]["build"]
    assert build["uses"] == "./.github/workflows/host-release.yml"
    assert build["with"] == {"ref": "${{ inputs.ref }}"}          # a ref: a trial run, nothing attached
    checkout = next(s for s in wf["jobs"]["publish"]["steps"] if s.get("uses", "").startswith("actions/checkout"))
    assert "with" not in checkout      # the token goes to this workflow's own upload script, not the ref's
