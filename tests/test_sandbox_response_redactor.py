"""Unit tests for the sandbox response redactor.

Covers TOML config loading and the pure recursive field-scrubbing
function over sample payloads.
"""

from __future__ import annotations

from pathlib import Path

from tests.sandbox._response_redactor import (  # private-import-allow: test-suite-internal helper
    JsonValue,
    load_redaction_config,
    redact,
)


def _write_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "_redaction.toml"
    config_path.write_text(
        '[placeholders]\naccountNumber = "<ACCOUNT_NUMBER>"\nportfolioId = "<PORTFOLIO_ID>"\n'
    )
    return config_path


class TestLoadRedactionConfig:
    def test_load_redaction_config_parses_placeholders_table(
        self, tmp_path: Path
    ) -> None:
        config_path = _write_config(tmp_path)

        config = load_redaction_config(config_path)

        assert config == {
            "accountNumber": "<ACCOUNT_NUMBER>",
            "portfolioId": "<PORTFOLIO_ID>",
        }


class TestRedact:
    def test_redact_replaces_configured_field(self) -> None:
        config = {"accountNumber": "<ACCOUNT_NUMBER>"}
        payload: dict[str, JsonValue] = {
            "accountNumber": "8904485001",
            "currency": "EUR",
            "units": 1.0,
        }

        result = redact(payload, config)

        assert result == {
            "accountNumber": "<ACCOUNT_NUMBER>",
            "currency": "EUR",
            "units": 1.0,
        }
        assert payload["accountNumber"] == "8904485001"

    def test_redact_leaves_unconfigured_fields_untouched(self) -> None:
        config = {"accountNumber": "<ACCOUNT_NUMBER>"}
        payload: dict[str, JsonValue] = {
            "isin": "US67066G1040",
            "exchange": "NAD",
            "units": 2,
        }

        result = redact(payload, config)

        assert result == payload

    def test_redact_replaces_nested_and_listed_fields(self) -> None:
        config = {"orderId": "<ORDER_ID>", "portfolioId": "<PORTFOLIO_ID>"}
        payload: dict[str, JsonValue] = {
            "portfolioId": "p-123",
            "orders": [
                {"orderId": "o-1", "units": 1.0, "filled": True},
                {"orderId": "o-2", "units": 2.5, "filled": False},
            ],
            "meta": {"nested": {"orderId": "o-deep", "label": "keep"}},
        }

        result = redact(payload, config)

        assert result == {
            "portfolioId": "<PORTFOLIO_ID>",
            "orders": [
                {"orderId": "<ORDER_ID>", "units": 1.0, "filled": True},
                {"orderId": "<ORDER_ID>", "units": 2.5, "filled": False},
            ],
            "meta": {"nested": {"orderId": "<ORDER_ID>", "label": "keep"}},
        }
