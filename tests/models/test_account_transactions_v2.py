"""Parse guards for the V2 account-transaction model family.

Two provenances are deliberately kept apart, and each test says which one it
is drawing on:

* **Observed.** Everything the committed corpus at
  ``docs/api_official/captured_responses/account_transactions_v2/`` actually
  witnesses is parsed straight from that file.
* **Swagger-derived synthetic.** ``deviseDetails`` and ``cancellationType``
  appear in none of the 669 rows the sandbox probe observed — the account
  settles everything in its own EUR and holds nothing still cancellable — so
  the corpus carries no evidence for them and none can be claimed. Their
  Known Absence is recorded in
  ``docs/api_official/captured_responses/README.md``; the fixtures below are
  built from the Swagger schema alone and are labelled as such.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import smartbroker_plus_sdk
from smartbroker_plus_sdk import (
    AccountTransactionsV2,
    AccountTransactionV2,
    AdditionalInformationV2,
    CancellationType,
    InstrumentType,
    TransactionSortField,
    TransactionState,
    TransactionType,
)

_CORPUS_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "api_official"
    / "captured_responses"
    / "account_transactions_v2"
    / "executed"
    / "GET_transactions.json"
)


def _corpus() -> dict[str, Any]:
    return json.loads(_CORPUS_PATH.read_text(encoding="utf-8"))


def _parsed_corpus() -> AccountTransactionsV2:
    return AccountTransactionsV2.model_validate(_corpus())


def _rows_with(block: str) -> list[dict[str, Any]]:
    return [row for row in _corpus()["accountTransactionList"] if block in row]


class TestObservedCorpusParses:
    """Every block the captured corpus witnesses binds to the model."""

    def test_the_envelope_counts_the_whole_result_set(self) -> None:
        parsed = _parsed_corpus()

        assert parsed.total_rows == _corpus()["totalRows"]
        assert len(parsed.account_transaction_list) == len(
            _corpus()["accountTransactionList"]
        )

    def test_every_captured_row_parses(self) -> None:
        parsed = _parsed_corpus()

        assert all(
            isinstance(row, AccountTransactionV2)
            for row in parsed.account_transaction_list
        )

    def test_account_details_carry_the_redacted_placeholders(self) -> None:
        first = _parsed_corpus().account_transaction_list[0]

        details = first.account_details
        assert details is not None
        assert details.account_currency == "EUR"
        assert details.account_product == "ACPSTDEUR"
        assert details.account_number == "<ACCOUNT_NUMBER>"
        assert details.iban == "<IBAN>"

    def test_the_counterparty_block_reuses_the_account_details_shape(self) -> None:
        first = _parsed_corpus().account_transaction_list[0]

        counter_party = first.account_details_counter_party
        assert counter_party is not None
        assert counter_party.customer_name == "<CUSTOMER_NAME>"
        assert counter_party.account_currency == "EUR"

    def test_security_details_parse_with_a_typed_instrument(self) -> None:
        witnessed = _rows_with("securityDetails")[0]

        security = AccountTransactionV2.model_validate(witnessed).security_details

        assert security is not None
        assert security.isin == witnessed["securityDetails"]["isin"]
        assert security.display_name == witnessed["securityDetails"]["displayName"]
        assert security.instrument_type is InstrumentType.SHARE

    def test_additional_information_parses_including_the_empty_block(self) -> None:
        rows = [
            AccountTransactionV2.model_validate(row)
            for row in _rows_with("additionalInformation")
        ]

        blocks = [row.additional_information for row in rows]
        assert all(isinstance(block, AdditionalInformationV2) for block in blocks)
        assert any(block.comment1 for block in blocks if block is not None)

    def test_the_transaction_state_and_type_parse_as_enums(self) -> None:
        states = {
            row.transaction_state for row in _parsed_corpus().account_transaction_list
        }
        types = {
            row.transaction_type for row in _parsed_corpus().account_transaction_list
        }

        assert TransactionState.CONFIRMED in states
        assert TransactionState.CANCELLED in states
        assert TransactionType.BUY in types

    def test_cancellable_parses_as_a_boolean(self) -> None:
        rows = _parsed_corpus().account_transaction_list

        assert all(row.cancellable is False for row in rows)

    def test_the_amount_is_a_signed_number_not_a_string(self) -> None:
        """V1 spells the amount as a string; V2 sends a JSON number."""
        rows = _parsed_corpus().account_transaction_list

        assert any(row.amount is not None and row.amount < 0 for row in rows)


class TestSwaggerDerivedSyntheticBlocks:
    """``deviseDetails`` and ``cancellationType`` — Known Absence, synthetic only.

    Neither block occurs anywhere in the captured corpus (see the Known
    Absences section of ``captured_responses/README.md``), so these fixtures
    are built from the Swagger schema and claim no observation.
    """

    def test_devise_details_parse_from_the_swagger_shape(self) -> None:
        synthetic = {
            "internalTransactionId": "SYNTHETIC-1",
            "deviseDetails": {
                "exchangeRate": 1.0842,
                "exchangeRateCounter": 1.0,
                "senderCurrency": "USD",
                "receiverCurrency": "EUR",
            },
        }

        devise = AccountTransactionV2.model_validate(synthetic).devise_details

        assert devise is not None
        assert devise.exchange_rate == pytest.approx(1.0842)
        assert devise.exchange_rate_counter == pytest.approx(1.0)
        assert devise.sender_currency == "USD"
        assert devise.receiver_currency == "EUR"

    def test_cancellation_type_parses_from_the_swagger_shape(self) -> None:
        synthetic = {
            "internalTransactionId": "SYNTHETIC-2",
            "cancellable": True,
            "cancellationType": "REVERSE",
        }

        parsed = AccountTransactionV2.model_validate(synthetic)

        assert parsed.cancellable is True
        assert parsed.cancellation_type is CancellationType.REVERSE

    def test_the_other_cancellation_type_is_bound_too(self) -> None:
        synthetic = {"cancellationType": "OFFSETTING_ENTRY"}

        parsed = AccountTransactionV2.model_validate(synthetic)

        assert parsed.cancellation_type is CancellationType.OFFSETTING_ENTRY


class TestEnumsMirrorSwagger:
    """Members are the Swagger enum verbatim, no more and no less."""

    def test_transaction_state_members(self) -> None:
        assert {member.value for member in TransactionState} == {
            "UNDER_RESERVE",
            "CANCELLED_UNDER_RESERVE",
            "UNCONFIRMED",
            "PRECONFIRMED",
            "CONFIRMED",
            "CANCELLED",
            "EXTERNALLY_PROCESSED",
            "MODIFIED_UNDER_RESERVE",
        }

    def test_cancellation_type_members(self) -> None:
        assert {member.value for member in CancellationType} == {
            "REVERSE",
            "OFFSETTING_ENTRY",
        }

    def test_the_date_mode_enum_is_deliberately_not_shipped_yet(self) -> None:
        """It belongs to the filter surface, which lands with the date filters.

        Adding it here would put an enum on the public surface that nothing
        serialises — a shape callers could import and pass nowhere.
        """
        assert not hasattr(smartbroker_plus_sdk, "TransactionDateMode")

    def test_transaction_sort_field_members(self) -> None:
        assert {member.value for member in TransactionSortField} == {
            "BOOKING_DATE",
            "VALUE_DATE",
            "TRANSACTION_TYPE",
        }
