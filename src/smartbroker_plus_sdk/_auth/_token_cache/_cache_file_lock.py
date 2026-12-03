"""Exclusive lock that serialises writers of the token cache file.

Every writer replaces the whole file with the store it read, so two writers
in flight would silently drop one another's rows. The lock is an OS lock on a
sibling file, held only for one read, change and replace; the OS releases it
when the holder exits, so a crash never leaves it behind.

Where the filesystem or platform cannot take the lock at all, the block runs
unlocked, as every write did before the lock existed, and one ``WARNING`` per
process says so. What that gives up: two processes writing at once may drop
one another's rows, and a conditional write's compare and replace are no
longer one step, so a write landing between them can still be overwritten.

On POSIX "cannot lock" is ``flock`` failing with ``ENOLCK``, ``ENOTSUP`` /
``EOPNOTSUPP`` or ``ENOSYS``, as on some network or FUSE mounts; any other
lock error is raised. On Windows the lock is polled with ``msvcrt.LK_NBLCK``,
which reports a lock another holder keeps as ``EACCES``: that keeps waiting,
and any other error counts as "cannot lock". The blocking ``LK_LOCK`` is not
used because it reports every failure, a held lock and a filesystem without
locks alike, as ``EDEADLOCK``, so it cannot tell the two apart.
"""

import errno
import logging
import os
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

_LOCK_MODE = 0o600
_LOCKED_BYTES = 1
_UNLOCKED_WARNING = (
    "The token cache's filesystem does not support file locks; concurrent"
    " writers are not serialised, so one may drop another's update."
)
# Taken once and never released: the first unlocked write warns, later ones do not.
_warning_latch = threading.Lock()

if sys.platform == "win32":
    import msvcrt

    _POLL_S = 0.05

    def _acquire(fd: int) -> bool:
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, _LOCKED_BYTES)
            except OSError as exc:
                if exc.errno != errno.EACCES:
                    return False
                time.sleep(_POLL_S)
            else:
                return True

    def _release(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, _LOCKED_BYTES)

else:
    import fcntl

    _UNSUPPORTED = frozenset(
        (errno.ENOLCK, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS)
    )

    def _acquire(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as exc:
            if exc.errno not in _UNSUPPORTED:
                raise
            return False
        return True

    def _release(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _warn_once() -> None:
    if _warning_latch.acquire(blocking=False):
        logger.warning(_UNLOCKED_WARNING)


@contextmanager
def cache_file_lock(lock_path: Path) -> Iterator[None]:
    """Hold the exclusive lock at ``lock_path`` for the ``with`` block.

    Waits, on every platform, for as long as another holder keeps the lock.
    Not reentrant: a holder that asks again for the same path waits forever.
    Runs the block unlocked where the filesystem does not support locks;
    see the module docstring for what that gives up.

    Args:
        lock_path: The lock file, created on first use.

    Yields:
        Nothing; the lock is held while the block runs.
    """
    with _opened(lock_path) as fd, _held(fd):
        yield


@contextmanager
def _opened(lock_path: Path) -> Iterator[int]:
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, _LOCK_MODE)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _held(fd: int) -> Iterator[None]:
    if not _acquire(fd):
        _warn_once()
        yield
        return
    try:
        yield
    finally:
        _release(fd)
