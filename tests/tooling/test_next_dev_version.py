"""Tests for tools/next_dev_version.py — the ``.devN`` test release version.

The index serves the ``releases`` object with its keys in text order, so
``1.0.0.dev9`` sorts after ``1.0.0.dev10`` and ``0.9.0`` after ``0.10.0``.
The script must take the most recently uploaded release instead. Each index
here is made-up JSON whose upload times follow the order a case lists its
releases in, serialized with its keys in text order as the index serves them,
so the last key is not the newest upload wherever the order matters.

The workflow passes the HTTP status the index answered with: only a 200 body
is read, a 404 means the project is not on the index yet, and anything else,
like malformed index data, ends in the script's own refusal and exit code 1.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import pytest

from tools import next_dev_version

FIRST_UPLOAD = 1
OK = 200
NOT_FOUND = 404
REFUSAL = "no test release version: "


def _index(*versions: str) -> Dict[str, Any]:
    """Build an index whose releases were uploaded in the order given."""
    return {
        "releases": {
            version: [_file(minute)]
            for minute, version in enumerate(versions, start=FIRST_UPLOAD)
        },
    }


def _file(minute: int) -> Dict[str, str]:
    return {"upload_time_iso_8601": f"2026-01-01T00:{minute:02d}:00.000000Z"}


def _run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index: Dict[str, Any],
    version_txt: str = "1.0.0\n",
    extra: Sequence[str] = (),
) -> Tuple[int, str, str]:
    body = json.dumps(index, sort_keys=True).encode()
    return _run_raw(tmp_path, capsys, body, version_txt, extra=extra)


def _run_raw(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index_body: bytes,
    version_txt: str,
    status: int = OK,
    extra: Sequence[str] = (),
) -> Tuple[int, str, str]:
    index_path = tmp_path / "index.json"
    index_path.write_bytes(index_body)
    version_path = tmp_path / "version.txt"
    version_path.write_text(version_txt, encoding="utf-8")

    exit_code = next_dev_version.main(
        ["--http-status", str(status), *extra, str(index_path), str(version_path)]
    )

    captured = capsys.readouterr()
    return exit_code, captured.out.strip(), captured.err


def _minimum(value: str) -> List[str]:
    """Pass a minimum the way the workflow does, bound to the option by ``=``.

    The ``=`` binds any value to the option, one starting with ``-`` included,
    so the option's own check refuses it rather than the argument parser.
    """
    return [f"--min-dev-number={value}"]


def _dev_line(base: str, last: int) -> List[str]:
    return [f"{base}.dev{number}" for number in range(1, last + 1)]


@pytest.mark.parametrize(
    ("uploaded", "expected"),
    [
        (_dev_line("1.0.0", 9), "1.0.0.dev10"),
        (_dev_line("1.0.0", 10), "1.0.0.dev11"),
    ],
)
def test_the_newest_dev_release_is_incremented(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    uploaded: List[str],
    expected: str,
) -> None:
    # given
    index = _index(*uploaded)

    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index)

    # then
    assert (exit_code, printed) == (0, expected)


@pytest.mark.parametrize(
    ("uploaded", "expected"),
    [
        (["0.9.0", "0.9.1", "0.9.1.dev1", "0.10.0"], "0.10.0.dev1"),
        (["1.0.1", *_dev_line("1.0.1", 3), "1.0.2"], "1.0.2.dev1"),
    ],
)
def test_a_newer_final_release_starts_a_dev_line_on_its_version(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    uploaded: List[str],
    expected: str,
) -> None:
    # given
    index = _index(*uploaded)

    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index)

    # then
    assert (exit_code, printed) == (0, expected)


def test_a_release_without_files_is_ignored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a deleted release listed after the newest upload
    index = _index(*_dev_line("1.0.0", 2))
    index["releases"]["9.9.9"] = []

    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index)

    # then
    assert (exit_code, printed) == (0, "1.0.0.dev3")


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        ({"releases": {"2.3.4.dev1": [], "2.3.4.dev3": []}}, "2.3.4.dev4"),
        ({"releases": {"2.3.4.dev2": [], "1.0.0.dev9": []}}, "2.3.4.dev3"),
    ],
    ids=["deleted-dev-releases", "deleted-on-another-base"],
)
def test_without_an_upload_deleted_dev_numbers_on_the_version_file_are_skipped(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index: Dict[str, Any],
    expected: str,
) -> None:
    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index, version_txt="2.3.4\n")

    # then
    assert (exit_code, printed) == (0, expected)


@pytest.mark.parametrize(
    "index",
    [
        {"releases": {}},
        {"releases": {"0.1.0": []}},
    ],
    ids=["no-releases", "only-deleted-releases"],
)
def test_without_a_release_the_version_file_seeds_the_first_dev_release(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], index: Dict[str, Any]
) -> None:
    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index, version_txt="2.3.4\n")

    # then
    assert (exit_code, printed) == (0, "2.3.4.dev1")


def test_a_project_not_on_the_index_yet_seeds_the_first_dev_release(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given the index's answer to an unknown project
    body = json.dumps({"message": "Not Found"}).encode()

    # when
    exit_code, printed, _ = _run_raw(
        tmp_path, capsys, body, "2.3.4\n", status=NOT_FOUND
    )

    # then
    assert (exit_code, printed) == (0, "2.3.4.dev1")


@pytest.mark.parametrize("status", [403, 429, 500, 503, 301])
def test_any_other_status_is_refused_even_with_a_json_body(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    # given an error body that looks like an index without releases
    body = json.dumps({"message": "Too Many Requests"}).encode()

    # when
    exit_code, printed, error = _run_raw(tmp_path, capsys, body, "2.3.4\n", status)

    # then
    assert (exit_code, printed) == (1, "")
    assert error.startswith(REFUSAL)
    assert str(status) in error


def test_a_successful_answer_without_releases_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # when
    exit_code, printed, error = _run(tmp_path, capsys, {"message": "Not Found"})

    # then
    assert (exit_code, printed) == (1, "")
    assert error.startswith(REFUSAL)


@pytest.mark.parametrize("version_txt", ["2.3\n", "2.3.4.dev1\n", "\n", "٢.٣.٤\n"])
def test_a_version_file_that_is_not_a_final_version_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version_txt: str
) -> None:
    # when
    exit_code, printed, error = _run(
        tmp_path, capsys, {"releases": {}}, version_txt=version_txt
    )

    # then
    assert (exit_code, printed) == (1, "")
    assert "version.txt" in error


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        (_index("1.0.0.dev1", "1.0.0.dev3", "1.0.0.dev2"), "1.0.0.dev4"),
        # A deleted release's file names cannot be uploaded again, so its
        # number is skipped rather than wedging every later test release.
        (
            {"releases": {"1.0.0.dev4": [_file(FIRST_UPLOAD)], "1.0.0.dev5": []}},
            "1.0.0.dev6",
        ),
        (
            {
                "releases": {
                    "1.0.0.dev7": [],
                    "1.0.1.dev2": [_file(FIRST_UPLOAD)],
                    "1.0.1.dev9": [],
                    "1.0.0.dev1": [_file(FIRST_UPLOAD + 1)],
                },
            },
            "1.0.0.dev8",
        ),
    ],
    ids=["uploaded-earlier", "deleted", "other-base-ignored"],
)
def test_the_highest_dev_number_on_the_newest_base_is_incremented(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index: Dict[str, Any],
    expected: str,
) -> None:
    # when
    exit_code, printed, _ = _run(tmp_path, capsys, index)

    # then
    assert (exit_code, printed) == (0, expected)


@pytest.mark.parametrize(
    "newest",
    ["1.1.0rc1", "1.1.0\n", "1.1.0.dev2\n", "١.١.٠"],
    ids=["pre-release", "trailing-newline", "dev-trailing-newline", "non-ascii-digits"],
)
def test_a_newest_release_outside_the_version_scheme_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], newest: str
) -> None:
    # given
    index = _index("1.0.0", newest)

    # when
    exit_code, printed, error = _run(tmp_path, capsys, index)

    # then
    assert (exit_code, printed) == (1, "")
    assert repr(newest) in error


@pytest.mark.parametrize(
    "page", ["<html>Service Unavailable</html>", "[]"], ids=["html", "array"]
)
def test_an_index_response_that_is_not_a_json_object_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], page: str
) -> None:
    # when
    exit_code, printed, error = _run_raw(tmp_path, capsys, page.encode(), "1.0.0\n")

    # then
    assert (exit_code, printed) == (1, "")
    assert "index" in error


def _malformed(files: Any) -> bytes:
    return json.dumps({"releases": {"1.0.0.dev1": files}}).encode()


@pytest.mark.parametrize(
    "body",
    [
        _malformed([{"filename": "made-up.whl"}]),
        _malformed({"filename": "made-up.whl"}),
        _malformed(["made-up.whl"]),
        _malformed([{"upload_time_iso_8601": "yesterday"}]),
        _malformed([{"upload_time_iso_8601": 20260101}]),
        json.dumps(
            {
                "releases": {
                    "1.0.0.dev1": [{"upload_time_iso_8601": "2026-01-01T00:01:00"}],
                    "1.0.0.dev2": [_file(FIRST_UPLOAD + 1)],
                },
            }
        ).encode(),
        json.dumps({"releases": ["1.0.0.dev1"]}).encode(),
        b'{"releases": {"1.0.0.dev1": []}, "info": "\xff\xfe"}',
    ],
    ids=[
        "missing-upload-time",
        "files-not-a-list",
        "file-not-an-object",
        "unreadable-upload-time",
        "upload-time-not-text",
        "naive-and-aware-times",
        "releases-not-an-object",
        "not-utf-8",
    ],
)
def test_malformed_index_data_is_refused_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: bytes
) -> None:
    # when
    exit_code, printed, error = _run_raw(tmp_path, capsys, body, "1.0.0\n")

    # then
    assert (exit_code, printed) == (1, "")
    assert error.startswith(REFUSAL)
    assert "Traceback" not in error


@pytest.mark.parametrize(
    ("index", "version_txt", "minimum", "expected"),
    [
        # 1.0.0.dev5 was deleted as a whole release: the index no longer
        # lists it, but its file names stay reserved.
        (_index(*_dev_line("1.0.0", 4)), "1.0.0\n", "6", "1.0.0.dev6"),
        (_index(*_dev_line("1.0.0", 4)), "1.0.0\n", "2", "1.0.0.dev5"),
        ({"releases": {}}, "1.0.0\n", "3", "1.0.0.dev3"),
        (_index(*_dev_line("1.0.0", 4)), "2.0.0\n", "6", "1.0.0.dev6"),
        (_index("1.0.0", "1.0.0.dev1"), "2.0.0\n", "6", "1.0.0.dev6"),
    ],
    ids=[
        "above-the-listed",
        "below-the-listed",
        "no-release",
        "uploaded-base-over-version-file",
        "final-base-over-version-file",
    ],
)
def test_a_minimum_dev_number_lifts_the_next_version_on_the_chosen_base(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index: Dict[str, Any],
    version_txt: str,
    minimum: str,
    expected: str,
) -> None:
    # when
    exit_code, printed, _ = _run(
        tmp_path, capsys, index, version_txt, extra=_minimum(minimum)
    )

    # then
    assert (exit_code, printed) == (0, expected)


def test_the_highest_minimum_dev_number_the_workflow_admits_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # when
    exit_code, printed, _ = _run(
        tmp_path, capsys, _index("1.0.0.dev1"), extra=_minimum("999999")
    )

    # then
    assert (exit_code, printed) == (0, "1.0.0.dev999999")


@pytest.mark.parametrize(
    "minimum",
    [
        "0",
        "-1",
        "06",
        "+6",
        " 6",
        "6\n",
        "1000000",
        pytest.param("1" * 5000, id="beyond-int-parsing"),
        "six",
        "",
        "--help",
        "-h",
        "--",
    ],
)
def test_a_minimum_dev_number_outside_1_to_999999_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], minimum: str
) -> None:
    # when
    with pytest.raises(SystemExit) as refused:
        _run(tmp_path, capsys, _index("1.0.0.dev1"), extra=_minimum(minimum))

    # then
    captured = capsys.readouterr()
    assert refused.value.code != 0
    assert captured.out == ""
    assert "not a whole number from 1 to 999999" in captured.err
