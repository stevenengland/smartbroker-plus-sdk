"""Developer tooling: unasync twin generator and check/test wrappers.

Marks ``tools`` as a regular package so ``from tools import unasync`` resolves
unambiguously in editors (pyright) as well as the CLI gate. Running any module
here as a script (``python tools/unasync.py``) is unaffected.
"""
