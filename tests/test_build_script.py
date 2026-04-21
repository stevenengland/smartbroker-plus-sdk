"""Import-smoke test for tools/build.py.

Keeps the module under pyright/CI so breakage surfaces before a release run.
"""

import importlib.util
import types
from pathlib import Path


def test_build_script_is_importable() -> None:
    """tools/build.py can be imported without errors."""
    build_script = Path(__file__).resolve().parent.parent / "tools" / "build.py"
    spec = importlib.util.spec_from_file_location(
        "tools_build",
        build_script,
    )
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert isinstance(module, types.ModuleType)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert hasattr(module, "main")
