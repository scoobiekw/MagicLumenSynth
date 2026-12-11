"""Which release workflows build on a release (scoobiekw/MagicMoireStudio#60).

MagicLumenSynth's releases are tagged magiclumensynth-v*; the repo once held Magic Moire Studio too
(tags v*), so a release tagged otherwise builds nothing.
Each workflow is read as GitHub does: its `on:` triggers, then each job's `if:` evaluated against
the release event (the expressions here use only ==, !=, ||, && and startsWith).
"""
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


def _evaluate(expression, github):
    """A job's `if:` as GitHub evaluates it, for the operators these workflows use."""
    expr = expression.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    expr = expr.replace("||", " or ").replace("&&", " and ")
    expr = re.sub(r"!(?!=)", " not ", expr)
    return bool(eval(expr, {"__builtins__": {}},
                     {"github": github, "startsWith": lambda s, p: str(s).lower().startswith(p.lower())}))


def _jobs_on_release(name, tag):
    """The jobs of workflow `name` that run when a release tagged `tag` is published."""
    wf = _load(name)
    on = wf["on"]
    if "release" not in on or "published" not in on["release"]["types"]:
        return []
    github = SimpleNamespace(event_name="release",
                             event=SimpleNamespace(release=SimpleNamespace(tag_name=tag)))
    return [job for job, spec in wf["jobs"].items() if _evaluate(spec.get("if", "true"), github)]


HOST = ["host-release.yml"]


@pytest.mark.parametrize("name", HOST)
def test_host_workflow_builds_magiclumensynth_releases_only(name):
    assert _jobs_on_release(name, "magiclumensynth-v0.1.0")
    assert _jobs_on_release(name, "v1.6.0") == []


def test_every_release_workflow_is_tested_here():
    """A new workflow that builds on releases has to be tested here."""
    on_release = sorted(n for n in os.listdir(WORKFLOWS) if n.endswith(".yml")
                        and "release" in (_load(n)["on"] or {}))
    assert on_release == sorted(HOST)


def test_mac_build_says_why_it_uses_the_camera():
    """macOS denies or stops a bundled app that opens a camera (Camera In) unless its Info.plist has
    NSCameraUsageDescription. PyInstaller writes none, so the build adds it, signs the app again (the
    signature covers Info.plist), and the release workflow checks the built app has it. The bundle
    can't be sealed whole (Syphon.framework), so a failed signing warns and the build goes on: as a
    fatal error it stopped 0.2.2's Mac builds."""
    with open(os.path.join(ROOT, "build_lumensynth_mac.sh"), encoding="utf-8") as f:
        build = f.read()
    build = build[build.index("pyinstaller "):]                  # after the app is built
    usage = re.search(r'^CAMERA_USAGE="([^"]+)"', build, re.M)
    assert usage and "camera" in usage.group(1).lower()
    plist = build.index('plutil -replace NSCameraUsageDescription -string "$CAMERA_USAGE" "$APP/Contents/Info.plist"')
    sign = re.search(r'^codesign --force --deep --sign - "\$APP"(.*)$', build, re.M)
    assert sign and plist < sign.start() and "||" in sign.group(1)          # warns, never stops the build
    steps = [s.get("run", "") for job in _load("host-release.yml")["jobs"].values() for s in job["steps"]]
    assert any("plutil -extract NSCameraUsageDescription" in run for run in steps)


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


def test_the_windows_build_collects_soundcard():
    """Audio from output devices (MagicLumenSynth#124) reads WASAPI loopback with soundcard, whose
    cffi declarations are data files (mediafoundation.py.h) the build must carry. Windows only."""
    with open(os.path.join(ROOT, "build_lumensynth.bat"), encoding="utf-8") as f:
        assert "--collect-all soundcard" in f.read()
    with open(os.path.join(ROOT, "requirements", "app-windows.txt"), encoding="utf-8") as f:
        assert any(line.split("#")[0].strip() == "soundcard" for line in f)
