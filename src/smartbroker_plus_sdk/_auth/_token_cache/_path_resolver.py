"""Resolve the filesystem path for the token cache directory."""

import os
from pathlib import Path
from typing import Optional

_DEFAULT_SUBDIR = "smartbroker-plus"
_FILENAME = "tokens.json"


def resolve_cache_dir(
    flag_value: Optional[str] = None,
    env_var: str = "SMARTBROKER_CACHE_DIR",
) -> Path:
    """Resolve the cache directory with precedence: flag > env > XDG > ~/.cache.

    Args:
        flag_value: Explicit path supplied via CLI flag or config.
        env_var: Name of the environment variable to consult.

    Returns:
        Absolute or relative ``Path`` to the chosen cache directory.
    """
    if flag_value:
        return Path(flag_value)
    env_val = os.environ.get(env_var)
    if env_val:
        return Path(env_val)
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / _DEFAULT_SUBDIR
    return Path.home() / ".cache" / _DEFAULT_SUBDIR
