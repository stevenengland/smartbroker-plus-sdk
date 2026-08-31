"""Corpus guard for captured RFC 9457 error bodies under ``errors/``.

Network-free. Loads committed ``errors/<messageKey>.json`` fixtures (when
present) and asserts the vendor key table in ``_error_mapping.py`` maps
each ``messageKey`` to its typed error. ``MININVAMOUNT_EXCEEDS_BP`` is
un-provokable on the sandbox (buying power exceeds every resolvable
asset's minimum — see the corpus README), so its surface is asserted to be
resolved either as a committed fixture or a documented Known Absence,
while the message-key map is asserted to already route the key to its
typed exception.
"""

import json
from pathlib import Path

import pytest

from smartbroker_plus_sdk import ProblemDetail
from smartbroker_plus_sdk.exceptions import (
    MinimumInvestmentExceedsBuyingPowerError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk._error_mapping import _MESSAGE_KEY_MAP

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CORPUS = _REPO_ROOT / "docs" / "api_official" / "captured_responses"
_ERRORS_DIR = _CORPUS / "errors"
_README = _CORPUS / "README.md"
_MININVAMOUNT_KEY = "MININVAMOUNT_EXCEEDS_BP"


def _committed_error_fixtures() -> list[Path]:
    if not _ERRORS_DIR.is_dir():
        return []
    return sorted(_ERRORS_DIR.glob("*.json"))


@pytest.mark.parametrize(
    "fixture",
    _committed_error_fixtures(),
    ids=lambda fixture: fixture.stem,
)
def test_committed_error_fixture_maps_to_its_typed_exception(fixture: Path) -> None:
    payload = json.loads(fixture.read_text(encoding="utf-8"))

    problem = ProblemDetail.model_validate(payload)

    assert problem.message_key == fixture.stem
    assert problem.message_key in _MESSAGE_KEY_MAP
    assert issubclass(_MESSAGE_KEY_MAP[problem.message_key], SmartbrokerApiError)


def test_mininvamount_message_key_maps_to_its_typed_exception() -> None:
    mapped = _MESSAGE_KEY_MAP[_MININVAMOUNT_KEY]

    assert mapped is MinimumInvestmentExceedsBuyingPowerError


def test_mininvamount_surface_is_a_fixture_or_a_documented_known_absence() -> None:
    fixture = _ERRORS_DIR / f"{_MININVAMOUNT_KEY}.json"
    if fixture.exists():
        problem = ProblemDetail.model_validate(
            json.loads(fixture.read_text(encoding="utf-8"))
        )
        assert problem.message_key == _MININVAMOUNT_KEY
        return

    readme = _README.read_text(encoding="utf-8")
    assert _MININVAMOUNT_KEY in readme
    assert "intentionally absent" in readme
