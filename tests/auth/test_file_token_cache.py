"""Tests for FileTokenCache."""

import errno
import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from mockito import when

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk import UnparsableRow


def _make_token(suffix: str = "") -> CachedToken:
    return CachedToken(
        access_token="access{0}".format(suffix),
        refresh_token="refresh{0}".format(suffix),
        expires_at=1_700_000_000.0,
    )


class TestSaveLoadRoundTrip:
    def test_save_then_load_returns_same_token(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        token = _make_token()
        cache.save("k1", token)
        loaded = cache.load("k1")
        assert loaded == token

    def test_multiple_keys_coexist(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("a", _make_token("_a"))
        cache.save("b", _make_token("_b"))
        assert cache.load("a") == _make_token("_a")
        assert cache.load("b") == _make_token("_b")


class TestLoadEdgeCases:
    def test_load_missing_file_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        assert cache.load("missing") is None

    def test_load_missing_key_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("other", _make_token())
        assert cache.load("nonexistent") is None

    def test_load_corrupt_json_returns_none(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        (tmp_path / "tokens.json").write_text(
            "{{{invalid",
            encoding="utf-8",
        )
        cache = FileTokenCache(tmp_path)
        with caplog.at_level(logging.WARNING):
            assert cache.load("any") is None
        assert "Corrupt token cache" in caplog.text

    def test_load_schema_version_mismatch_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        bad_entry = _make_token().to_dict()
        bad_entry["schema_version"] = 99
        (tmp_path / "tokens.json").write_text(
            json.dumps({"k": bad_entry}),
            encoding="utf-8",
        )
        cache = FileTokenCache(tmp_path)
        assert cache.load("k") is None


class TestDelete:
    def test_delete_removes_key(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("k1", _make_token())
        cache.delete("k1")
        assert cache.load("k1") is None

    def test_delete_missing_key_is_idempotent(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.delete("never_existed")

    def test_delete_missing_key_on_nonempty_file(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("a", _make_token())
        cache.delete("b")
        assert cache.load("a") is not None

    def test_delete_without_a_cache_file_creates_nothing(
        self,
        tmp_path: Path,
    ) -> None:
        cache_dir = tmp_path / "never-written"
        FileTokenCache(cache_dir).delete("k")
        assert not cache_dir.exists()


class TestKeys:
    def test_keys_lists_saved_entries(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("x", _make_token())
        cache.save("y", _make_token())
        assert sorted(cache.keys()) == ["x", "y"]

    def test_keys_empty_when_no_file(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        assert cache.keys() == []


class TestDirectoryAndFilePermissions:
    def test_directory_created_if_missing(
        self,
        tmp_path: Path,
    ) -> None:
        subdir = tmp_path / "nested" / "cache"
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        assert subdir.is_dir()

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_directory_mode_is_0700(self, tmp_path: Path) -> None:
        subdir = tmp_path / "new_dir"
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        actual = subdir.stat().st_mode & 0o777
        assert actual == 0o700

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_file_mode_is_0600(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("k", _make_token())
        token_file = tmp_path / "tokens.json"
        actual = os.stat(token_file).st_mode & 0o777
        assert actual == 0o600

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_preexisting_directory_mode_corrected_to_0700(
        self,
        tmp_path: Path,
    ) -> None:
        subdir = tmp_path / "cache"
        subdir.mkdir(mode=0o755)
        assert subdir.stat().st_mode & 0o777 == 0o755
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        assert subdir.stat().st_mode & 0o777 == 0o700


class _HeldToken(CachedToken):
    """A token whose serialisation waits, holding its save mid-write."""

    _inside: threading.Event
    _go_on: threading.Event

    def __init__(self, inside: threading.Event, go_on: threading.Event) -> None:
        super().__init__(access_token="held", refresh_token="held", expires_at=1.0)
        object.__setattr__(self, "_inside", inside)
        object.__setattr__(self, "_go_on", go_on)

    def to_dict(self) -> dict[str, object]:
        self._inside.set()
        self._go_on.wait(timeout=5)
        return super().to_dict()


class TestConcurrentWriters:
    def test_a_save_keeps_the_row_another_writer_saved_meanwhile(
        self, tmp_path: Path
    ) -> None:
        inside, go_on = threading.Event(), threading.Event()
        cache = FileTokenCache(tmp_path)
        first = threading.Thread(
            target=cache.save, args=("held", _HeldToken(inside, go_on))
        )
        second = threading.Thread(
            target=FileTokenCache(tmp_path).save, args=("other", _make_token())
        )

        first.start()
        assert inside.wait(timeout=5)
        second.start()
        second.join(timeout=0.2)
        assert second.is_alive()
        go_on.set()
        first.join(timeout=5)
        second.join(timeout=5)

        assert cache.load("held") is not None
        assert cache.load("other") == _make_token()


class TestFailedReplace:
    def test_cleanup_never_closes_a_descriptor_opened_after_the_temp_file_closed(
        self, tmp_path: Path
    ) -> None:
        reopened: list[int] = []

        def replace_after_another_open(src: str, dst: str) -> None:
            reopened.extend(os.pipe())
            raise OSError("replace failed")

        when(os).replace(...).thenAnswer(replace_after_another_open)

        with pytest.raises(OSError, match="replace failed"):
            FileTokenCache(tmp_path).save("k", _make_token())

        for fd in reopened:
            os.fstat(fd)
            os.close(fd)


_UNSUPPORTED_LOCK_ERRNOS = sorted(
    {errno.ENOLCK, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}
)
_NO_LOCK_TIMEOUT_S = 60
_NO_LOCK_WARNING = "concurrent writers are not serialised"
# Run in a fresh interpreter: the warning is emitted once per process.
_WRITES_WITHOUT_A_LOCK = """
import fcntl
import logging
import os
import sys
from pathlib import Path

from smartbroker_plus_sdk import CachedToken, FileTokenCache


def refuse(fd, operation):
    raise OSError(int(sys.argv[2]), os.strerror(int(sys.argv[2])))


fcntl.flock = refuse
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
logging.getLogger().addHandler(handler)
logging.getLogger().setLevel(logging.WARNING)
cache = FileTokenCache(Path(sys.argv[1]))
for key in ("a", "b"):
    cache.save(key, CachedToken(access_token=key, refresh_token=key, expires_at=1.0))
cache.delete("a")
print(",".join(cache.keys()))
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock path")
class TestALockTheFilesystemCannotTake:
    @pytest.mark.parametrize(
        "code", _UNSUPPORTED_LOCK_ERRNOS, ids=lambda code: errno.errorcode[code]
    )
    def test_writes_go_ahead_unlocked_with_one_warning(
        self, tmp_path: Path, code: int
    ) -> None:
        child = subprocess.run(
            [sys.executable, "-c", _WRITES_WITHOUT_A_LOCK, str(tmp_path), str(code)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_NO_LOCK_TIMEOUT_S,
            check=False,
        )

        assert child.returncode == 0, child.stderr
        assert child.stdout.strip() == "b"
        warnings = [
            line for line in child.stderr.splitlines() if line.startswith("WARNING")
        ]
        assert len(warnings) == 1, child.stderr
        assert _NO_LOCK_WARNING in warnings[0]

    def test_any_other_lock_error_is_raised(self, tmp_path: Path) -> None:
        import fcntl

        def refuse(fd: int, operation: int) -> None:
            raise OSError(errno.EIO, os.strerror(errno.EIO))

        when(fcntl).flock(...).thenAnswer(refuse)
        cache = FileTokenCache(tmp_path)

        with pytest.raises(OSError) as raised:
            cache.save("k", _make_token())

        assert raised.value.errno == errno.EIO
        assert cache.load("k") is None


class TestReadRow:
    def test_a_missing_key_reads_as_no_row(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("other", _make_token())

        assert cache.read_row("k1") is None

    def test_a_valid_row_reads_as_its_token(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        token = _make_token()
        cache.save("k1", token)

        assert cache.read_row("k1") == token

    @pytest.mark.parametrize(
        "content", [{"access_token": "only"}, "not an object"], ids=["fields", "type"]
    )
    def test_a_malformed_row_reads_as_unparsable(
        self, tmp_path: Path, content: object
    ) -> None:
        (tmp_path / "tokens.json").write_text(
            json.dumps({"k1": content}), encoding="utf-8"
        )

        assert FileTokenCache(tmp_path).read_row("k1") is UnparsableRow.ROW

    @pytest.mark.parametrize(
        "content",
        [None, {"access_token": "only"}, "not an object"],
        ids=["missing", "fields", "type"],
    )
    def test_load_still_answers_none_for_no_token(
        self, tmp_path: Path, content: object
    ) -> None:
        rows = {} if content is None else {"k1": content}
        (tmp_path / "tokens.json").write_text(json.dumps(rows), encoding="utf-8")

        assert FileTokenCache(tmp_path).load("k1") is None

    def test_load_still_answers_a_valid_rows_token(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        token = _make_token()
        cache.save("k1", token)

        assert cache.load("k1") == token
