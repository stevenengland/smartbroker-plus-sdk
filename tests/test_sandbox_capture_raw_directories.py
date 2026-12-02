"""Unit tests for the capture script's raw-response directories.

Raw, unredacted responses are written only into private temporary
directories that the capture script creates and removes, on return and on
any exception, for the readonly surfaces and for the mutating run.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, NamedTuple, Optional

import httpx
import pytest
from mockito import mock, verify, when

from tests.sandbox import _descriptor_driver, _readonly_capture, capture_responses
from tests.sandbox._response_recorder import record_response

_CAPTURE_DIR_ENV = "SB_SANDBOX_CAPTURE_DIR"
_SANDBOX_ORIGIN = "https://api.sand.example.com"
_POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes not enforced on Windows"
)


def _recording_call(
    method: str,
    path: str,
    body: object,
    seen: dict[Path, int],
    raises: Optional[BaseException] = None,
) -> Callable[..., None]:
    """An SDK call stand-in that records its response the way the hook does.

    ``seen`` maps every raw capture directory the call wrote into to that
    directory's permission bits at the time of the call.
    """

    def _call(*_args: object, **_kwargs: object) -> None:
        capture_dir = Path(os.environ[_CAPTURE_DIR_ENV])
        seen[capture_dir] = stat.S_IMODE(capture_dir.stat().st_mode)
        request = httpx.Request(method, f"{_SANDBOX_ORIGIN}{path}")
        record_response(
            httpx.Response(200, content=json.dumps(body).encode(), request=request)
        )
        if raises is not None:
            raise raises

    return _call


@pytest.fixture
def scratch_tempdir(tmp_path: Path) -> Generator[Path, None, None]:
    """Send every temporary directory the code under test makes into ``tmp_path``.

    The tests assert that this directory is empty once a capture ends; it
    also keeps a failing run from leaving directories in the real system
    temp directory. ``tempfile.tempdir`` is the module's documented override.
    """
    scratch = tmp_path / "tempdir"
    scratch.mkdir()
    previous = tempfile.tempdir
    tempfile.tempdir = str(scratch)
    yield scratch
    tempfile.tempdir = previous


class _ReadonlySurface(NamedTuple):
    """One readonly capture surface and the response it records."""

    capture: Callable[..., Optional[Path]]
    method: str
    path: str
    body: object
    corpus_file: Path

    def recording_call(
        self, seen: dict[Path, int], raises: Optional[BaseException] = None
    ) -> Callable[..., None]:
        return _recording_call(self.method, self.path, self.body, seen, raises)


_TURBO_ISIN = "DE000GQ749P5"
_READONLY_SURFACES = [
    pytest.param(
        _ReadonlySurface(
            _readonly_capture.capture_readonly_v2_list,
            "GET",
            "/b2b/api/v2/portfolios/P-RO/orders/open",
            {"items": [], "size": 0, "total": 0},
            Path("orders_v2/open/GET_orders_open.json"),
        ),
        id="v2-list",
    ),
    pytest.param(
        _ReadonlySurface(
            _readonly_capture.capture_readonly_tradeability_turbo,
            "GET",
            f"/b2b/api/v2/portfolios/P-RO/tradeability/{_TURBO_ISIN}",
            {"tradeable": True},
            Path("tradeability/turbo/GET_tradeability_check.json"),
        ),
        id="tradeability-turbo",
    ),
    pytest.param(
        _ReadonlySurface(
            _readonly_capture.capture_readonly_stop_market_calculate,
            "POST",
            "/b2b/api/v1/portfolios/P-RO/orders/calculate/basic",
            {"orderData": {"isin": "DE0007100000"}},
            Path("stop_market/buy/POST_calculate.json"),
        ),
        id="stop-market-calculate",
    ),
    pytest.param(
        _ReadonlySurface(
            _readonly_capture.capture_error_mininvamount,
            "POST",
            "/b2b/api/v1/portfolios/P-RO/orders/calculate/basic",
            {"status": 400, "properties": {"messageKey": "MININVAMOUNT_EXCEEDS_BP"}},
            Path("errors/MININVAMOUNT_EXCEEDS_BP.json"),
        ),
        id="mininvamount-error",
    ),
]
_READONLY_ENV = {"SB_SANDBOX_PORTFOLIO_ID": "P-RO"}


@pytest.mark.usefixtures("scratch_tempdir")
@pytest.mark.parametrize("surface", _READONLY_SURFACES)
class TestReadonlyCaptureRawDirectory:
    """Raw, unredacted responses never outlive a readonly capture."""

    def _stub_capture(self, tmp_path: Path, call: Callable[..., None]) -> Path:
        corpus_root = tmp_path / "corpus"
        client = SimpleNamespace(
            orders=SimpleNamespace(list=call, calculate=call),
            tradeability=SimpleNamespace(check_tradeability=call),
        )
        when(_readonly_capture).corpus_writing_context(...).thenReturn(
            (corpus_root, {}, [])
        )
        when(_readonly_capture).build_mutating_client(...).thenReturn((client, mock()))
        return corpus_root

    def test_writes_the_corpus_then_removes_the_raw_directory(
        self, tmp_path: Path, scratch_tempdir: Path, surface: _ReadonlySurface
    ) -> None:
        # given
        seen: dict[Path, int] = {}
        corpus_root = self._stub_capture(tmp_path, surface.recording_call(seen))

        # when
        written = surface.capture(_READONLY_ENV)

        # then — the corpus came from the raw response, and the raw copy is gone
        assert written == corpus_root / surface.corpus_file
        assert (corpus_root / surface.corpus_file).is_file()
        assert len(seen) == 1
        assert [raw_dir for raw_dir in seen if raw_dir.exists()] == []
        assert list(scratch_tempdir.iterdir()) == []
        assert _CAPTURE_DIR_ENV not in os.environ

    def test_removes_the_raw_directory_when_the_call_is_interrupted(
        self, tmp_path: Path, scratch_tempdir: Path, surface: _ReadonlySurface
    ) -> None:
        # given — the operator presses Ctrl-C after the response was recorded
        seen: dict[Path, int] = {}
        corpus_root = self._stub_capture(
            tmp_path, surface.recording_call(seen, raises=KeyboardInterrupt())
        )

        # when
        with pytest.raises(KeyboardInterrupt):
            surface.capture(_READONLY_ENV)

        # then
        assert len(seen) == 1
        assert [raw_dir for raw_dir in seen if raw_dir.exists()] == []
        assert list(scratch_tempdir.iterdir()) == []
        assert not (corpus_root / surface.corpus_file).exists()
        assert _CAPTURE_DIR_ENV not in os.environ

    def test_builds_no_client_when_the_raw_directory_cannot_be_made(
        self, tmp_path: Path, surface: _ReadonlySurface
    ) -> None:
        # given
        self._stub_capture(tmp_path, surface.recording_call({}))
        when(tempfile).TemporaryDirectory(...).thenRaise(OSError("disk full"))

        # when
        with pytest.raises(OSError, match="disk full"):
            surface.capture(_READONLY_ENV)

        # then — no client was left open
        verify(_readonly_capture, times=0).build_mutating_client(...)

    @_POSIX_ONLY
    def test_the_raw_directory_is_private_to_the_operator(
        self, tmp_path: Path, surface: _ReadonlySurface
    ) -> None:
        # given
        seen: dict[Path, int] = {}
        self._stub_capture(tmp_path, surface.recording_call(seen))

        # when
        surface.capture(_READONLY_ENV)

        # then
        assert list(seen.values()) == [0o700]


_MUTATING_KEYS = [("market", "buy"), ("limit", "sell")]
_MUTATING_ENV = {"SB_SANDBOX_MUTATING_PORTFOLIO_ID": "P-MUT"}
# Permission bits of each directory, keyed by its path.
_DirModes = dict[Path, int]


def _assert_teardown_ran_once_inside_the_raw_root(
    seen: _DirModes, at_teardown: list[_DirModes]
) -> None:
    verify(capture_responses, times=1)._teardown_capture_run(...)
    assert [set(raw_roots) for raw_roots in at_teardown] == [
        {raw_dir.parent for raw_dir in seen}
    ]


@pytest.mark.usefixtures("scratch_tempdir")
class TestMutatingCaptureRawDirectories:
    """Raw, unredacted responses never outlive the mutating capture run."""

    def _stub_run(
        self,
        tmp_path: Path,
        seen: dict[Path, int],
        raises: Optional[BaseException],
        at_teardown: Optional[list[_DirModes]] = None,
    ) -> Path:
        corpus_root = tmp_path / "corpus"
        scratch = Path(tempfile.gettempdir())
        call = _recording_call(
            "POST",
            "/b2b/api/v1/portfolios/P-MUT/orders/calculate/basic",
            {"orderData": {"isin": "DE0007100000"}},
            seen,
        )

        def _dispatch(*_args: object, **_kwargs: object) -> None:
            call()
            if raises is not None and len(seen) == len(_MUTATING_KEYS):
                raise raises

        when(capture_responses).corpus_writing_context(...).thenReturn(
            (corpus_root, {}, [])
        )
        when(capture_responses).capture_readonly_surfaces(...).thenReturn([])
        when(capture_responses).build_mutating_client(...).thenReturn((mock(), mock()))
        when(capture_responses).run_stamped_descriptors(...).thenReturn(
            [(model, direction, mock()) for model, direction in _MUTATING_KEYS]
        )
        when(_descriptor_driver)._dispatch_descriptor(...).thenAnswer(_dispatch)

        def _teardown(*_args: object, **_kwargs: object) -> None:
            # Records the raw root directories present while the teardown runs.
            if at_teardown is not None:
                at_teardown.append(
                    {
                        raw_root: stat.S_IMODE(raw_root.stat().st_mode)
                        for raw_root in scratch.glob("sandbox-capture-raw-*")
                    }
                )

        when(capture_responses)._teardown_capture_run(...).thenAnswer(_teardown)
        return corpus_root

    def test_writes_the_corpus_then_removes_every_raw_directory(
        self, tmp_path: Path, scratch_tempdir: Path
    ) -> None:
        # given
        seen: dict[Path, int] = {}
        at_teardown: list[_DirModes] = []
        corpus_root = self._stub_run(tmp_path, seen, None, at_teardown)

        # when
        exit_code = capture_responses._capture_all(_MUTATING_ENV)

        # then — one raw directory per (model, direction), each one gone
        assert exit_code == 0
        for model, direction in _MUTATING_KEYS:
            assert (corpus_root / model / direction / "POST_calculate.json").is_file()
        assert len(seen) == len(_MUTATING_KEYS)
        assert [raw_dir for raw_dir in seen if raw_dir.exists()] == []
        assert list(scratch_tempdir.iterdir()) == []
        assert _CAPTURE_DIR_ENV not in os.environ
        _assert_teardown_ran_once_inside_the_raw_root(seen, at_teardown)

    def test_removes_every_raw_directory_when_the_run_is_interrupted(
        self, tmp_path: Path, scratch_tempdir: Path
    ) -> None:
        # given — the operator presses Ctrl-C during the last descriptor
        seen: dict[Path, int] = {}
        at_teardown: list[_DirModes] = []
        corpus_root = self._stub_run(tmp_path, seen, KeyboardInterrupt(), at_teardown)

        # when
        with pytest.raises(KeyboardInterrupt):
            capture_responses._capture_all(_MUTATING_ENV)

        # then — the placed orders were still torn down
        assert len(seen) == len(_MUTATING_KEYS)
        assert [raw_dir for raw_dir in seen if raw_dir.exists()] == []
        assert list(scratch_tempdir.iterdir()) == []
        assert not corpus_root.exists()
        assert _CAPTURE_DIR_ENV not in os.environ
        _assert_teardown_ran_once_inside_the_raw_root(seen, at_teardown)

    def test_builds_no_client_when_the_raw_directory_cannot_be_made(
        self, tmp_path: Path
    ) -> None:
        # given
        self._stub_run(tmp_path, {}, None)
        when(tempfile).TemporaryDirectory(...).thenRaise(OSError("disk full"))

        # when
        with pytest.raises(OSError, match="disk full"):
            capture_responses._capture_all(_MUTATING_ENV)

        # then — no client was left open
        verify(capture_responses, times=0).build_mutating_client(...)

    @_POSIX_ONLY
    def test_every_raw_directory_is_private_to_the_operator(
        self, tmp_path: Path
    ) -> None:
        # given
        seen: dict[Path, int] = {}
        at_teardown: list[_DirModes] = []
        self._stub_run(tmp_path, seen, None, at_teardown)

        # when
        capture_responses._capture_all(_MUTATING_ENV)

        # then — the per-key directories and the parent operators look for
        assert len(seen) == len(_MUTATING_KEYS)
        assert set(seen.values()) == {0o700}
        assert [set(raw_roots.values()) for raw_roots in at_teardown] == [{0o700}]
