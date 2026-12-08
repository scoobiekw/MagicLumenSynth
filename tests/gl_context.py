"""A standalone OpenGL context for the GL tests: they skip where none can be made (the Windows
CI runner has no GPU), unless REQUIRE_GL is set, as on the Linux llvmpipe CI job, where a
missing context (or moderngl) is a failure rather than a quiet skip."""
import importlib
import os

import pytest

REQUIRED = bool(os.environ.get("REQUIRE_GL"))


def standalone_context(require):
    """A moderngl context of at least GL `require` (330 = 3.3), or skip the test."""
    moderngl = importlib.import_module("moderngl") if REQUIRED else pytest.importorskip("moderngl")
    try:
        return moderngl.create_standalone_context(require=require)
    except Exception as e:
        if REQUIRED:
            pytest.fail(f"REQUIRE_GL is set but there is no OpenGL {require / 100:.1f} context: {e}")
        pytest.skip(f"no OpenGL {require / 100:.1f} context: {e}")
