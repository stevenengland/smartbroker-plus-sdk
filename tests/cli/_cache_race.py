"""Another process changing the cache at a chosen moment of a command.

A command lists the token cache before it reads anything else, and reads a
credential's token row through ``FileTokenCache.read_row``, which ``load``
also goes through, so a read by either is seen. Arming a change on one of
those public calls makes it land at that point of the command, as a
concurrent ``sbplus`` would. The change is handed a token cache on the
command's cache directory.

A stub's answer never sees the instance; the cache holds no state beyond its
directory, so one on the command's directory stands in. This assumes the
command reads that directory: one pointed elsewhere would be served this
directory's rows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from mockito import when

from smartbroker_plus_sdk import FileTokenCache

_Change = Callable[[FileTokenCache], None]


def before_first_listing(cache_dir: Path, change: _Change) -> None:
    """Run ``change`` once, just before the command first lists the token cache.

    That is where the command starts reading the cache, so the command finds
    the change as if it had been made before it started.

    Args:
        cache_dir: The command's cache directory.
        change: What the other process does.
    """
    cache = FileTokenCache(cache_dir)
    original = FileTokenCache.keys
    pending = [change]

    def listing() -> list[str]:
        if pending:
            pending.pop()(cache)
        return original(cache)

    when(FileTokenCache).keys().thenAnswer(listing)


def after_first_row_read(
    cache_dir: Path, change: _Change, key: Optional[str] = None
) -> None:
    """Run ``change`` once, right after the command first reads a token row.

    Args:
        cache_dir: The command's cache directory.
        change: What the other process does.
        key: Only a read of this row arms it; any row when ``None``.
    """
    cache = FileTokenCache(cache_dir)
    original = FileTokenCache.read_row
    pending = [change]

    def reading(wanted: str) -> Any:
        found = original(cache, wanted)
        if pending and key in (None, wanted):
            pending.pop()(cache)
        return found

    when(FileTokenCache).read_row(...).thenAnswer(reading)


def before_row_read(cache_dir: Path, change: _Change, key: str) -> None:
    """Run ``change`` once, just before the command reads ``key``'s token row.

    Args:
        cache_dir: The command's cache directory.
        change: What the other process does.
        key: The row whose read it precedes.
    """
    cache = FileTokenCache(cache_dir)
    original = FileTokenCache.read_row
    pending = [change]

    def reading(wanted: str) -> Any:
        if pending and wanted == key:
            pending.pop()(cache)
        return original(cache, wanted)

    when(FileTokenCache).read_row(...).thenAnswer(reading)
