"""Unit tests for the ``sbplus`` agent skill's redaction filter.

The filter is exercised the way an agent actually uses it — as a
subprocess reading stdin and writing stdout — because that pipe *is* its
public interface, and because the script is copied out of this repository
by the skill installer and must therefore run standalone.
"""

from __future__ import annotations

import json
import os
import pkgutil
import subprocess
import sys
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from inspect import getmembers, isclass
from pathlib import Path
from typing import Any, Iterator, Mapping, get_args, get_origin

from pydantic import BaseModel

from smartbroker_plus_sdk import _models  # private-import-allow: alias audit

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _REPO_ROOT / "skills" / "sbplus" / "redact.py"
_CORPUS = _REPO_ROOT / "docs" / "api_official" / "captured_responses"
_SENTINEL = "UNREDACTED-VALUE"


def _load_filter() -> Any:
    """Import the shipped filter by path — it lives outside the package."""
    spec = spec_from_file_location("sbplus_skill_redact", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_filter = _load_filter()


def _models_declared() -> Iterator[type[BaseModel]]:
    """Yield every Pydantic model the SDK declares."""
    for found in pkgutil.iter_modules(_models.__path__):
        module = import_module(f"{_models.__name__}.{found.name}")
        for _, member in getmembers(module, isclass):
            if issubclass(member, BaseModel) and member is not BaseModel:
                yield member


def _wire_names() -> set[str]:
    """Collect every alias the SDK models can emit through ``by_alias=True``."""
    return {
        field.alias or name
        for model in _models_declared()
        for name, field in model.model_fields.items()
    }


def _is_mapping(annotation: Any) -> bool:
    """Report whether a model annotation contains a mapping anywhere inside it."""
    if get_origin(annotation) in {dict, Mapping}:
        return True
    return any(_is_mapping(arg) for arg in get_args(annotation))


def _map_valued_wire_names() -> set[str]:
    """Collect aliases whose value is a map keyed by data rather than wire names."""
    return {
        field.alias or name
        for model in _models_declared()
        for name, field in model.model_fields.items()
        if _is_mapping(field.annotation)
    }


def _repopulate(node: Any, sentinel: str) -> Any:
    """Put a recognisable value back wherever the corpus holds a placeholder."""
    if isinstance(node, dict):
        return {key: _repopulate(entry, sentinel) for key, entry in node.items()}
    if isinstance(node, list):
        return [_repopulate(entry, sentinel) for entry in node]
    if isinstance(node, str) and node.startswith("<") and node.endswith(">"):
        return sentinel
    return node


def _run(
    payload: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        input=payload,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={**os.environ, **(env or {})},
        encoding="utf-8",
        errors="replace",
    )


def _redact_json(payload: Any, *args: str) -> Any:
    result = _run(json.dumps(payload), *args)
    assert result.returncode == 0, f"stderr={result.stderr!r}"
    return json.loads(result.stdout)


class TestEveryWireNameIsClassified:
    """No model field may reach an agent without someone having judged it.

    ``-o json`` renders through ``model_dump(by_alias=True)``, and no
    model sets ``extra``, so the set of wire names the CLI can emit is
    exactly the set of aliases declared in ``_models/``. That makes the
    audit finite: every one of those names must appear either in the
    filter's mask map or in its public allowlist. A vendor field added to
    a model without a decision fails here rather than surfacing in
    somebody's transcript.
    """

    def test_no_model_alias_is_left_unclassified(self) -> None:
        classified = set(_filter.PLACEHOLDERS) | _filter.PUBLIC_FIELDS
        contextual = {field for _, field, _ in _filter._CONTEXTUAL_RULES}

        unclassified = sorted(_wire_names() - classified - contextual)

        assert not unclassified, (
            "unclassified model fields — add each to PLACEHOLDERS (sensitive) "
            f"or PUBLIC_FIELDS (safe) in skills/sbplus/redact.py: {unclassified}"
        )

    def test_allowlist_does_not_drift_past_the_models(self) -> None:
        stale = sorted(_filter.PUBLIC_FIELDS - _wire_names())

        assert not stale, f"PUBLIC_FIELDS entries no model emits: {stale}"


class TestMapValuedFields:
    """A map keyed by data must survive being classified.

    ``partialExecutionSummaries`` is keyed by order number and
    ``properties`` by vendor extension name. Those keys are values, not
    wire names, so classifying that level deletes the whole map — a data
    loss rather than a leak, and one the name audit cannot see because
    these keys have no names to audit.
    """

    def test_every_map_valued_model_field_is_registered_as_an_index(self) -> None:
        unregistered = sorted(_map_valued_wire_names() - _filter._INDEX_FIELDS)

        assert not unregistered, (
            "map-valued model fields missing from _INDEX_FIELDS in "
            f"skills/sbplus/redact.py — their contents would be erased: {unregistered}"
        )

    def test_partial_execution_summary_survives_and_is_still_classified(self) -> None:
        payload = {
            "partialExecutionSummaries": {
                "14929061": {
                    "isin": "DE0007100000",
                    "units": 5,
                    "accountNumber": "8904485001",
                }
            }
        }

        redacted = _redact_json(payload)

        assert redacted == {
            "partialExecutionSummaries": {
                "14929061": {
                    "isin": "DE0007100000",
                    "units": 5,
                    "accountNumber": "<ACCOUNT_NUMBER>",
                }
            }
        }

    def test_problem_detail_message_key_survives(self) -> None:
        payload = {"status": 400, "properties": {"messageKey": "ORDER_REJECTED"}}

        redacted = _redact_json(payload)

        assert redacted == {
            "status": 400,
            "properties": {"messageKey": "ORDER_REJECTED"},
        }

    def test_identifier_shaped_value_in_the_extension_bag_is_scrubbed(self) -> None:
        payload = {"properties": {"vendorHint": "see DE00000000001234567890"}}

        redacted = _redact_json(payload)

        assert redacted == {"properties": {"vendorHint": "see <IBAN>"}}


class TestFailsClosed:
    """An unrecognised field is masked, not passed through.

    The skill is installed once and then runs against whatever SDK
    version the operator has. Passing unknown fields through would mean a
    field added after installation leaks by default, which is the failure
    mode this filter exists to prevent.
    """

    def test_unrecognised_field_is_masked(self) -> None:
        redacted = _redact_json({"taxIdentificationNumber": "DE123456789"})

        assert redacted == {"taxIdentificationNumber": "<REDACTED>"}

    def test_free_text_transaction_detail_is_masked_by_its_key_sibling(self) -> None:
        payload = {"key": "Empfänger", "value": "Erika Mustermann", "type": "TEXT"}

        redacted = _redact_json(payload)

        assert redacted == {
            "key": "Empfänger",
            "value": "<FREE_TEXT>",
            "type": "TEXT",
        }

    def test_priced_value_outside_a_detail_pair_survives(self) -> None:
        redacted = _redact_json({"value": 1234.5, "currency": "EUR"})

        assert redacted == {"value": 1234.5, "currency": "EUR"}


class TestCapturedCorpusCoverage:
    """The filter must mask whatever the capture pipeline masks.

    ``docs/api_official/captured_responses/`` is the observed-reality
    corpus, already redacted by ``tests/sandbox/_response_redactor.py``.
    Every placeholder in it marks a field that pipeline judged sensitive,
    so re-populating those fields with recognisable values and running
    the result through this filter proves the two agree — and keeps them
    agreeing as the corpus grows.
    """

    def test_no_field_the_capture_pipeline_masks_survives_the_filter(self) -> None:
        documents = [
            _repopulate(json.loads(path.read_text(encoding="utf-8")), _SENTINEL)
            for path in sorted(_CORPUS.rglob("*.json"))
        ]
        assert documents, f"no corpus documents found under {_CORPUS}"

        redacted = _redact_json(documents)

        assert _SENTINEL not in json.dumps(redacted)


class TestNonJsonFallback:
    """Error text is the other leak channel, and it is not JSON.

    ``sbplus`` writes failures to stderr, where messages embed the very
    identifiers the agent redirected stdout to avoid. The agent reads
    that captured text back through this filter, so non-JSON input must
    be scrubbed and passed through rather than rejected.
    """

    def test_iban_shaped_token_in_plain_text_is_scrubbed(self) -> None:
        result = _run("Transfer to DE00000000001234567890 was declined.\n")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "Transfer to <IBAN> was declined.\n"

    def test_non_ascii_plain_text_survives_a_hostile_child_locale(self) -> None:
        """The filter reads and writes UTF-8 whatever codec the child's locale picks.

        ``PYTHONIOENCODING`` stands in for the Windows runner, where the
        child's stdio codec is cp1252 rather than UTF-8. Reading stdin
        through the locale's codec fails outright on the first non-ASCII
        byte, which on the plain-text path is an operator's own error text.
        """
        result = _run(
            "Uberweisung an M\u00fcller \u2014 DE00000000001234567890.\n",
            env={"PYTHONIOENCODING": "ascii"},
        )

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "Uberweisung an M\u00fcller \u2014 <IBAN>.\n"

    def test_empty_input_produces_empty_output_without_failing(self) -> None:
        result = _run("")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == ""

    def test_operator_supplied_portfolio_id_is_scrubbed_verbatim(self) -> None:
        result = _run(
            "No portfolio with id pf-abc-1 found.\n",
            env={"SMARTBROKER_PORTFOLIO": "pf-abc-1"},
        )

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "No portfolio with id <PORTFOLIO_ID> found.\n"


class TestBareIdHeuristic:
    """``id`` is ambiguous on the wire and is resolved by its siblings.

    A portfolio serialises its primary key as ``id`` — the very same key
    an order uses for the value the agent needs in order to act. Neither
    can be decided by key name alone, so the enclosing object is asked
    what it is: a portfolio announces itself with ``portfolioName``,
    ``portfolioType`` and ``tradingAllowed``.
    """

    def test_id_is_masked_when_siblings_identify_a_portfolio(self) -> None:
        payload = {
            "id": "PF-9931",
            "portfolioName": "Depot A",
            "portfolioType": "SECURITIES",
            "tradingAllowed": True,
            "currency": "EUR",
        }

        redacted = _redact_json(payload)

        assert redacted == {
            "id": "<PORTFOLIO_ID>",
            "portfolioName": "<CUSTOMER_NAME>",
            "portfolioType": "SECURITIES",
            "tradingAllowed": True,
            "currency": "EUR",
        }

    def test_order_id_and_number_survive_so_the_agent_can_still_act(self) -> None:
        payload = {
            "id": 4471,
            "number": "ORD0001",
            "isin": "DE0007100000",
            "assetName": "Test Asset",
            "direction": "BUY",
            "exchange": "XETRA",
            "units": 10.0,
            "status": "OPEN",
            "isCancellable": True,
        }

        redacted = _redact_json(payload)

        assert redacted == payload

    def test_mask_id_flag_forces_the_mask_on_an_unrecognised_shape(self) -> None:
        payload = {"id": "unknown-shape-1", "status": "OPEN"}

        redacted = _redact_json(payload, "--mask-id")

        assert redacted == {"id": "<PORTFOLIO_ID>", "status": "OPEN"}


class TestIdentifierMasking:
    def test_iban_is_replaced_with_placeholder(self) -> None:
        redacted = _redact_json({"iban": "DE00000000001234567890"})

        assert redacted == {"iban": "<IBAN>"}

    def test_every_agreed_identifier_field_is_masked(self) -> None:
        payload = {
            "accountNumber": "8904485001",
            "accountNumberForPayment": "8904485002",
            "accountId": "acc-1",
            "portfolioId": "pf-1",
            "depotNumber": "8904485003",
            "profileId": "prof-1",
            "iban": "DE00000000001234567890",
            "customerName": "Ada Lovelace",
            "firstName": "Ada",
            "lastName": "Lovelace",
        }

        redacted = _redact_json(payload)

        assert redacted == {
            "accountNumber": "<ACCOUNT_NUMBER>",
            "accountNumberForPayment": "<ACCOUNT_NUMBER>",
            "accountId": "<ACCOUNT_ID>",
            "portfolioId": "<PORTFOLIO_ID>",
            "depotNumber": "<PORTFOLIO_ID>",
            "profileId": "<PROFILE_ID>",
            "iban": "<IBAN>",
            "customerName": "<CUSTOMER_NAME>",
            "firstName": "<CUSTOMER_NAME>",
            "lastName": "<CUSTOMER_NAME>",
        }

    def test_identifiers_nested_in_dicts_and_lists_are_replaced(self) -> None:
        payload = {
            "accountTransactionList": [
                {
                    "accountDetails": {"iban": "DE00000000001234567890"},
                    "amount": 150000,
                }
            ]
        }

        redacted = _redact_json(payload)

        assert redacted == {
            "accountTransactionList": [
                {"accountDetails": {"iban": "<IBAN>"}, "amount": 150000}
            ]
        }
