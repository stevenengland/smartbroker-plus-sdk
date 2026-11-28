"""Corpus guard for captured RFC 9457 error bodies under ``errors/``.

Network-free. Each committed ``errors/<messageKey>.json`` fixture (when
present) is answered to a client call with the status it records, and must
raise a typed error rather than the status fallback that a key the SDK does
not know would get. ``MININVAMOUNT_EXCEEDS_BP`` is un-provokable on the
sandbox (buying power exceeds every resolvable asset's minimum — see the
corpus README), so its surface is asserted to be resolved either as a
committed fixture or a documented Known Absence, while a client call answered
with its problem body is asserted to already raise its typed exception.
"""

import json
from pathlib import Path

import pytest

from smartbroker_plus_sdk import ProblemDetail
from smartbroker_plus_sdk.exceptions import (
    MinimumInvestmentExceedsBuyingPowerError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._public_client import (
    wire_client,
)
from tests._wire_shapes import (
    problem_body,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CORPUS = _REPO_ROOT / "docs" / "api_official" / "captured_responses"
_ERRORS_DIR = _CORPUS / "errors"
_README = _CORPUS / "README.md"
_MININVAMOUNT_KEY = "MININVAMOUNT_EXCEEDS_BP"
_REFUSAL_STATUS = 400
_UNKNOWN_KEY = "NOT_A_KEY_THE_SDK_KNOWS"
_PORTFOLIO_ID = "P-1"
_CALCULATE_PATH = f"{B2B}/portfolios/{_PORTFOLIO_ID}/orders/calculate/basic"
_ORDER = OrderRequest(
    direction=OrderDirection.BUY,
    isin="US67066G1040",
    exchange="NAD",
    model=OrderModel.MARKET,
    units=1.0,
)


def _committed_error_fixtures() -> list[Path]:
    if not _ERRORS_DIR.is_dir():
        return []
    return sorted(_ERRORS_DIR.glob("*.json"))


def _raised_by(body: dict[str, object], status: int) -> SmartbrokerApiError:
    """Answer one order calculation with ``body`` and return what it raised.

    A POST is never replayed, so a server-error fixture raises at once
    instead of waiting out the retry backoff a GET would sleep through.
    """
    broker = FakeBroker()
    broker.on("POST", _CALCULATE_PATH, status=status, json=body)
    with pytest.raises(SmartbrokerApiError) as raised:
        wire_client(broker).orders.calculate(_PORTFOLIO_ID, _ORDER)
    return raised.value


def _with_message_key(body: dict[str, object], key: str) -> dict[str, object]:
    properties = body.get("properties")
    extensions = dict(properties) if isinstance(properties, dict) else {}
    return {**body, "properties": {**extensions, "messageKey": key}}


@pytest.mark.parametrize(
    "fixture",
    _committed_error_fixtures(),
    ids=lambda fixture: fixture.stem,
)
def test_committed_error_fixture_maps_to_its_typed_exception(fixture: Path) -> None:
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    problem = ProblemDetail.model_validate(payload)
    assert problem.message_key == fixture.stem
    status = problem.status or _REFUSAL_STATUS

    raised = _raised_by(payload, status)
    fallback = _raised_by(_with_message_key(payload, _UNKNOWN_KEY), status)

    assert raised.message_key == fixture.stem
    assert raised.__class__ is not fallback.__class__


def test_mininvamount_message_key_maps_to_its_typed_exception() -> None:
    raised = _raised_by(
        problem_body(_MININVAMOUNT_KEY, _REFUSAL_STATUS),
        _REFUSAL_STATUS,
    )

    assert raised.__class__ is MinimumInvestmentExceedsBuyingPowerError
    assert raised.message_key == _MININVAMOUNT_KEY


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
