"""Compute the next ``.devN`` test release version from the Test PyPI index.

The index serves its ``releases`` object with the keys in text order, so the
last key is not the latest release: ``1.0.0.dev9`` sorts after
``1.0.0.dev10``. The latest release is the one whose files were uploaded
most recently; its base version (``X.Y.Z``) is the one the next test release
continues. The ``.devN`` number is one above the highest on that base over
every release the index lists, those whose files were all deleted included:
a deleted release's file names cannot be uploaded again. When no release has
files, ``version.txt`` gives the base and the same numbering applies.

The caller passes the HTTP status the index answered with. Only a 200 body is
read; a 404 means the project is not on the index yet, so ``.dev1`` on
``version.txt`` comes next; any other status, and any index data this script cannot
read, is refused with exit code 1.

Deleting a whole release drops it from the index while its file names stay
reserved, so its number can come back and fail the upload. ``--min-dev-number``
recovers from that: the next number is at least the one given, on the base the
rules above chose.

Standard library only, so it runs in the release build job, which installs
nothing but the build tooling.

Usage::

    python tools/next_dev_version.py --http-status <code>
        [--min-dev-number <n>] <index.json> <version.txt>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

_FINAL = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_DEV = re.compile(r"(?P<base>[0-9]+\.[0-9]+\.[0-9]+)\.dev(?P<number>[0-9]+)")
_MIN_DEV_NUMBER = re.compile(r"[1-9][0-9]{0,5}")
_HTTP_OK = 200
_HTTP_NOT_FOUND = 404
_UPLOAD_TIME = "upload_time_iso_8601"

Releases = Mapping[str, Sequence[datetime]]


def _newest_upload(releases: Releases) -> Optional[str]:
    uploaded = {version: times for version, times in releases.items() if times}
    if not uploaded:
        return None
    return max(uploaded, key=lambda version: max(uploaded[version]))


def _version_file_base(base_version: str) -> str:
    if not _FINAL.fullmatch(base_version):
        raise ValueError(
            f"version.txt does not hold an X.Y.Z version: {base_version!r}"
        )
    return base_version


def _base_of(version: str) -> str:
    if _FINAL.fullmatch(version):
        return version
    dev = _DEV.fullmatch(version)
    if dev is None:
        raise ValueError(f"unexpected version on the index: {version!r}")
    return dev.group("base")


def _dev_number(version: str, base: str) -> int:
    dev = _DEV.fullmatch(version)
    if dev is None or dev.group("base") != base:
        return 0
    return int(dev.group("number"))


def next_dev_version(
    releases: Releases, base_version: str, minimum_dev_number: int
) -> str:
    """Return the version a test release publishes next.

    Args:
        releases: Each version on the index with the upload times of its
            files; a deleted release has none.
        base_version: The contents of ``version.txt``.
        minimum_dev_number: The lowest ``.devN`` number to return, for a
            number whose release was deleted from the index.

    Returns:
        The next ``.devN`` version on the base of the most recently
        uploaded release, or on ``version.txt`` when nothing was uploaded:
        one above the highest ``.devN`` the index lists on that base, or
        ``minimum_dev_number`` when that is higher.

    Raises:
        ValueError: When the newest release or ``version.txt`` is outside the
            version scheme.
    """
    newest = _newest_upload(releases)
    if newest is None:
        base = _version_file_base(base_version)
    else:
        base = _base_of(newest)
    highest = max((_dev_number(version, base) for version in releases), default=0)
    return f"{base}.dev{max(highest + 1, minimum_dev_number)}"


def _upload_time(version: str, upload: object) -> datetime:
    stamp = upload.get(_UPLOAD_TIME) if isinstance(upload, dict) else None
    if not isinstance(stamp, str):
        raise ValueError(f"a file of {version} has no upload time")
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        raise ValueError(f"a file of {version} has an unreadable upload time") from None
    if moment.tzinfo is None:
        raise ValueError(f"a file of {version} has an upload time without a zone")
    return moment


def _upload_times(version: str, files: object) -> List[datetime]:
    if not isinstance(files, list):
        raise ValueError(f"the files of {version} are not a list")
    return [_upload_time(version, upload) for upload in files]


def _json_object(index_body: bytes) -> Dict[str, object]:
    try:
        index = json.loads(index_body.decode("utf-8"))
    except UnicodeDecodeError:
        raise ValueError("the index did not answer with UTF-8 text") from None
    except json.JSONDecodeError:
        raise ValueError("the index did not answer with JSON") from None
    if not isinstance(index, dict):
        raise ValueError("the index did not answer with a JSON object")
    return index


def _releases(index_body: bytes) -> Dict[str, List[datetime]]:
    releases = _json_object(index_body).get("releases")
    if not isinstance(releases, dict):
        raise ValueError("the index answered without a releases object")
    return {
        version: _upload_times(version, files) for version, files in releases.items()
    }


def _answered_releases(status: int, index_path: Path) -> Dict[str, List[datetime]]:
    if status == _HTTP_NOT_FOUND:
        return {}
    if status != _HTTP_OK:
        raise ValueError(f"the index answered with HTTP status {status}")
    return _releases(index_path.read_bytes())


def _version_for(
    status: int, index_path: Path, base_version: str, minimum_dev_number: int
) -> str:
    releases = _answered_releases(status, index_path)
    return next_dev_version(releases, base_version, minimum_dev_number)


def _min_dev_number(text: str) -> int:
    if not _MIN_DEV_NUMBER.fullmatch(text):
        raise argparse.ArgumentTypeError(
            f"not a whole number from 1 to 999999: {text!r}"
        )
    return int(text)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Print the next test release version, or refuse on stderr."""
    parser = argparse.ArgumentParser(
        description="compute the next .devN test release version"
    )
    parser.add_argument(
        "--http-status",
        type=int,
        required=True,
        help="the HTTP status the index answered with",
    )
    parser.add_argument(
        "--min-dev-number",
        type=_min_dev_number,
        default=1,
        help="the lowest .devN number the next version may take",
    )
    parser.add_argument("index", type=Path, help="the index's answer for the project")
    parser.add_argument("version_file", type=Path, help="the project's version.txt")
    args = parser.parse_args(argv)

    base_version = args.version_file.read_text(encoding="utf-8").strip()
    try:
        version = _version_for(
            args.http_status, args.index, base_version, args.min_dev_number
        )
    except ValueError as refusal:
        print(f"no test release version: {refusal}", file=sys.stderr)
        return 1
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
