"""Which release workflows build on which product's release (#60).

The repo releases two products: Magic Moire Studio (tags v*) and MagicLumenSynth (tags
magiclumensynth-v*). Publishing one product's release must not build or attach the other's files.
Each workflow is read as GitHub does: its `on:` triggers, then each job's `if:` evaluated against
the release event (the expressions here use only ==, !=, ||, && and startsWith).
"""
import os
import re
from types import SimpleNamespace

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".github", "workflows")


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


MMS = ["mac-release.yml", "resolume-plugin.yml"]
HOST = ["host-release.yml"]


@pytest.mark.parametrize("name", MMS)
def test_magic_moire_studio_workflows_build_its_releases_only(name):
    assert _jobs_on_release(name, "v1.6.0")
    assert _jobs_on_release(name, "v1.7.0-rc.1")
    assert _jobs_on_release(name, "magiclumensynth-v0.1.0") == []


@pytest.mark.parametrize("name", HOST)
def test_host_workflow_builds_magiclumensynth_releases_only(name):
    assert _jobs_on_release(name, "magiclumensynth-v0.1.0")
    assert _jobs_on_release(name, "v1.6.0") == []


def test_every_release_workflow_is_claimed_by_one_product():
    """A new workflow that builds on releases has to say whose releases (and be tested here)."""
    on_release = sorted(n for n in os.listdir(WORKFLOWS) if n.endswith(".yml")
                        and "release" in (_load(n)["on"] or {}))
    assert on_release == sorted(MMS + HOST)
