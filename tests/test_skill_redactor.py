"""Unit tests for the ``sbplus`` agent skill's redaction filter.

The filter is exercised the way an agent actually uses it — as a
subprocess reading stdin and writing stdout — because that pipe *is* its
public interface, and because the script is copied out of this repository
by the skill installer and must therefore run standalone.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator, Mapping, get_args, get_origin

from pydantic import BaseModel

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _REPO_ROOT / "skills" / "sbplus" / "redact.py"
_CORPUS = _REPO_ROOT / "docs" / "api_official" / "captured_responses"
_SENTINEL = "UNREDACTED-VALUE"
_PROBLEM_BODY = {
    "type": "about:blank",
    "title": "Not Found",
    "status": 404,
    "detail": "Order not found.",
    "instance": "/b2b/api/v1/portfolios/1234567890/orders/9",
    "properties": {"messageKey": "ORDER_NOT_FOUND"},
}

_TOKEN_ID = "3f2a9c1e-5b7d-4e0a-9c3b-1d2e3f4a5b6c"


def _load_filter() -> Any:
    """Import the shipped filter by path — it lives outside the package."""
    spec = spec_from_file_location("sbplus_skill_redact", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_filter = _load_filter()


_PUBLIC_NAMESPACES = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk.trading",
    "smartbroker_plus_sdk.market",
    "smartbroker_plus_sdk.account",
)


def _is_model(candidate: object) -> bool:
    return isinstance(candidate, type) and issubclass(candidate, BaseModel)


def _models_in(annotation: Any) -> Iterator[type[BaseModel]]:
    """Yield every model an annotation names, however deeply nested."""
    if _is_model(annotation):
        yield annotation
    for argument in get_args(annotation):
        yield from _models_in(argument)


def _exports(namespace: ModuleType) -> list[Any]:
    return [getattr(namespace, name) for name in namespace.__all__]


def _models_declared() -> Iterator[type[BaseModel]]:
    """Yield every Pydantic model a caller can be handed or can hand in.

    The walk starts at what the public namespaces export and follows field
    annotations, so a model reachable only as a nested field is audited too.
    Inherited fields are part of a subclass's own ``model_fields``, so a
    private base class contributes its aliases through its exported children.
    """
    pending = [
        exported
        for namespace in map(import_module, _PUBLIC_NAMESPACES)
        for exported in _exports(namespace)
        if _is_model(exported)
    ]
    seen: set[type[BaseModel]] = set()
    while pending:
        model = pending.pop()
        if model in seen:
            continue
        seen.add(model)
        yield model
        for field in model.model_fields.values():
            pending.extend(_models_in(field.annotation))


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
    exactly the set of aliases its models declare. That makes the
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

    def test_labelled_epoch_in_the_extension_bag_is_still_masked(self) -> None:
        """The epoch exemption is for 2FA command output, not vendor strings."""
        payload = {"properties": {"vendorHint": "exp: 1767229200"}}

        redacted = _redact_json(payload)

        assert redacted == {"properties": {"vendorHint": "exp: <ACCOUNT_NUMBER>"}}


class TestProblemDetailsInstance:
    """A problem body's ``instance`` is the request path, ids and all.

    The path embeds whatever identifiers the request addressed, and the
    filter cannot enumerate which segments those are, so the member is
    masked whole. ``title``, ``detail`` and ``messageKey`` still carry
    the diagnosis.
    """

    def test_instance_is_masked_with_no_fragment_of_the_path_left(self) -> None:
        redacted = _redact_json(_PROBLEM_BODY)

        assert redacted["instance"] == "<REQUEST_PATH>"
        assert "1234567890" not in json.dumps(redacted)

    def test_the_rest_of_the_problem_body_survives(self) -> None:
        redacted = _redact_json(_PROBLEM_BODY)

        assert redacted == {**_PROBLEM_BODY, "instance": "<REQUEST_PATH>"}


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

    def test_free_text_detail_value_is_masked_by_its_key_sibling(self) -> None:
        """No model emits ``key`` any more, so it is unclassified and masked too."""
        payload = {"key": "Empfänger", "value": "Erika Mustermann", "type": "TEXT"}

        redacted = _redact_json(payload)

        assert redacted == {
            "key": "<REDACTED>",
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


class TestPlainTextShapes:
    """Plain text is matched by shape, and a shape is masked whole.

    The text path cannot know what a UUID means, so it names the shape
    rather than guessing at a meaning, and it never leaves a fragment
    behind for a later rule to half-mask.
    """

    def test_lower_case_uuid_is_masked_whole(self) -> None:
        result = _run("id: 3f2a9c1e-5b7d-4e0a-9c3b-1d2e3f4a5b6c\n")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "id: <UUID>\n"

    def test_upper_case_uuid_is_masked_whole(self) -> None:
        result = _run("id: 3F2A9C1E-5B7D-4E0A-9C3B-1D2E3F4A5B6C\n")

        assert result.stdout == "id: <UUID>\n"

    def test_all_digit_uuid_is_not_split_by_the_digit_run_rule(self) -> None:
        result = _run("id: 11111111-2222-3333-4444-555555555555\n")

        assert result.stdout == "id: <UUID>\n"

    def test_uuid_is_masked_whole_when_an_exported_literal_overlaps_it(self) -> None:
        result = _run(
            f"id: {_TOKEN_ID}\n",
            env={"SMARTBROKER_ACCOUNT": _TOKEN_ID.rsplit("-", 1)[1]},
        )

        assert result.stdout == "id: <UUID>\n"

    def test_unlabelled_long_digit_run_is_still_masked(self) -> None:
        result = _run("issued 1767225600 by the server\n")

        assert result.stdout == "issued <ACCOUNT_NUMBER> by the server\n"


class TestTextShapesFailClosed:
    """A matched shape is masked unless it is the one shape meant to survive.

    A shape added without a placeholder would otherwise print what it
    matched — and, matched first, shadow the digit-run rule as well.
    """

    def test_a_shape_without_a_placeholder_is_masked(self) -> None:
        match = re.fullmatch(r"(?P<unregistered>\d{8,})", "1234567890")
        assert match is not None

        assert _filter._placeholder_for(match) == "<REDACTED>"

    def test_the_labelled_epoch_is_the_shape_kept_as_matched(self) -> None:
        match = re.fullmatch(r"(?P<epoch>exp: \d{10})", "exp: 1767229200")
        assert match is not None

        assert _filter._placeholder_for(match) == "exp: 1767229200"


class TestTwoFactorCommandOutput:
    """What earlier releases' ``sbplus auth 2fa`` printed is text.

    An installed filter outlives the SDK version it shipped with, so it
    still meets that output: the token id must not reach the agent, but
    the epochs beside it are not identifiers.
    """

    def test_create_output_masks_the_token_id(self) -> None:
        result = _run(f"id: {_TOKEN_ID}\nstatus: PENDING\n")

        assert result.stdout == "id: <UUID>\nstatus: PENDING\n"

    def test_status_table_masks_the_id_and_keeps_the_epochs(self) -> None:
        rows = (
            "\u2502 2FA id             \u2502 {id} \u2502\n"
            "\u2502 2FA status         \u2502 APPROVED   \u2502\n"
            "\u2502 2FA iat            \u2502 1767225600 \u2502\n"
            "\u2502 2FA exp            \u2502 1767229200 \u2502\n"
        )

        result = _run(rows.format(id=_TOKEN_ID))

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == rows.format(id="<UUID>")

    def test_refresh_output_keeps_the_new_expiry(self) -> None:
        result = _run("Refreshed. New expiry: 1767229200\n")

        assert result.stdout == "Refreshed. New expiry: 1767229200\n"

    def test_a_run_longer_than_an_epoch_after_a_label_stays_masked(self) -> None:
        result = _run("exp: 1767229200123\n")

        assert result.stdout == "exp: <ACCOUNT_NUMBER>\n"

    def test_a_label_and_digits_on_separate_lines_stay_masked(self) -> None:
        result = _run("exp:\n1767229200\n")

        assert result.stdout == "exp:\n<ACCOUNT_NUMBER>\n"

    def test_a_label_as_a_path_segment_does_not_exempt_the_next_one(self) -> None:
        result = _run("GET /tokens/expiry/1767229200 failed\n")

        assert result.stdout == "GET /tokens/expiry/<ACCOUNT_NUMBER> failed\n"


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
