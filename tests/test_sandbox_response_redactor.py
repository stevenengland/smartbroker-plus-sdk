"""Unit tests for the sandbox response redactor.

Covers TOML config loading, the pure recursive field-scrubbing function
over sample payloads, and the shipped configuration's coverage of the
identifier fields the committed corpus actually carries.
"""

from __future__ import annotations

from pathlib import Path

from tests.sandbox._response_redactor import (  # private-import-allow: test-suite-internal helper
    JsonValue,
    load_redaction_config,
    redact,
)

_SHIPPED_CONFIG_PATH = (
    Path(__file__).resolve().parents[1] / "tests" / "sandbox" / "_redaction.toml"
)


def _write_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "_redaction.toml"
    config_path.write_text(
        '[placeholders]\naccountNumber = "<ACCOUNT_NUMBER>"\nportfolioId = "<PORTFOLIO_ID>"\n',
        encoding="utf-8",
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


class TestShippedConfigCoversTransactionIdentifiers:
    """The shipped config must reach the identifiers a V2 transaction carries.

    A V2 account transaction nests its identifiers two levels down, in
    ``accountDetails`` and ``accountDetailsCounterParty``. The counterparty
    block is the sharper case: on a SEPA credit entry it carries an
    *external* IBAN and the counterparty's name, neither of which appears
    anywhere else in the API surface.
    """

    def test_shipped_config_scrubs_nested_account_and_counterparty_identifiers(
        self,
    ) -> None:
        config = load_redaction_config(_SHIPPED_CONFIG_PATH)
        payload: dict[str, JsonValue] = {
            "accountTransactionList": [
                {
                    "accountDetails": {
                        "accountNumber": "1234567890",
                        "iban": "DE00000000001234567890",
                        "accountCurrency": "EUR",
                    },
                    "accountDetailsCounterParty": {
                        "iban": "DE00000000000987654321",
                        "customerName": "Ada Lovelace",
                        "accountCurrency": "EUR",
                    },
                    "amount": 150000,
                }
            ]
        }

        result = redact(payload, config)

        assert result == {
            "accountTransactionList": [
                {
                    "accountDetails": {
                        "accountNumber": "<ACCOUNT_NUMBER>",
                        "iban": "<IBAN>",
                        "accountCurrency": "EUR",
                    },
                    "accountDetailsCounterParty": {
                        "iban": "<IBAN>",
                        "customerName": "<CUSTOMER_NAME>",
                        "accountCurrency": "EUR",
                    },
                    "amount": 150000,
                }
            ]
        }

    def test_shipped_config_leaves_security_and_comment_fields_intact(self) -> None:
        config = load_redaction_config(_SHIPPED_CONFIG_PATH)
        payload: dict[str, JsonValue] = {
            "securityDetails": {
                "isin": "DE0007100000",
                "displayName": "Mercedes-Benz Group AG",
                "unitInfo": "STK               1",
            },
            "additionalInformation": {"comment1": "DE0007100000 MERCEDES-BENZ GRP NA"},
        }

        result = redact(payload, config)

        assert result == payload
