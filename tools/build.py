"""Reproducible build script — produces sdist + wheel and validates with twine."""

import glob
import shutil
import subprocess  # noqa: S404
import sys


def _run(cmd: list[str]) -> int:
    result = subprocess.run(cmd)  # noqa: S603
    return result.returncode


def _clean() -> None:
    for path in ["dist", "build"]:
        shutil.rmtree(path, ignore_errors=True)
    for egg_info in glob.glob("*.egg-info"):
        shutil.rmtree(egg_info, ignore_errors=True)
    for egg_info in glob.glob("src/*.egg-info"):
        shutil.rmtree(egg_info, ignore_errors=True)


def main() -> int:
    """Build sdist + wheel and run twine check.

    Returns:
        Exit code — 0 on success, first non-zero returncode on failure.
    """
    _clean()

    steps = [
        [sys.executable, "-m", "pip", "install", "build", "twine"],
        [sys.executable, "-m", "build"],
        [sys.executable, "-m", "twine", "check", "dist/*"],
    ]

    for step in steps:
        code = _run(step)
        if code != 0:
            return code

    return 0


if __name__ == "__main__":
    sys.exit(main())
