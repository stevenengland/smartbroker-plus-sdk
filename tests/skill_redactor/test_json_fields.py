"""The JSON path: every member judged by its field name and its schema."""

from __future__ import annotations

import json

import pytest

from tests.skill_redactor._audit import (
    SENTINEL,
    corpus,
    map_valued_wire_names,
    public_strings,
    repopulate,
    wire_names,
)
from tests.skill_redactor._support import (
    OPERATOR_IDENTIFIERS,
    PROBLEM_BODY,
    TOKEN_ID,
    redact_json,
    redact_module,
)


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
        classified = set(redact_module.PLACEHOLDERS) | redact_module.PUBLIC_FIELDS
        contextual = {field for _, field, _ in redact_module._CONTEXTUAL_RULES}

        unclassified = sorted(wire_names() - classified - contextual)

        assert not unclassified, (
            "unclassified model fields — add each to PLACEHOLDERS (sensitive) "
            f"or PUBLIC_FIELDS (safe) in skills/sbplus/redact.py: {unclassified}"
        )

    def test_allowlist_does_not_drift_past_the_models(self) -> None:
        stale = sorted(redact_module.PUBLIC_FIELDS - wire_names())

        assert not stale, f"PUBLIC_FIELDS entries no model emits: {stale}"


class TestMapValuedFields:
    """A map-valued field must have a deliberate reading.

    ``partialExecutionSummaries`` is keyed by order number: those keys are
    values, not wire names, so classifying that level would delete the
    whole map. ``properties`` is keyed by vendor extension names, judged
    against an allowlist of their own. A map-valued field with neither
    reading would be erased or misjudged, and the name audit cannot see it.
    """

    def test_every_map_valued_model_field_is_registered(self) -> None:
        registered = set(redact_module._MAP_RULES)

        unregistered = sorted(map_valued_wire_names() - registered)

        assert not unregistered, (
            "map-valued model fields with no entry in _MAP_RULES in "
            f"skills/sbplus/redact.py: {unregistered}"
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

        redacted = redact_json(payload)

        assert redacted == {
            "partialExecutionSummaries": {
                "14929061": {
                    "isin": "DE0007100000",
                    "units": 5,
                    "accountNumber": "<ACCOUNT_NUMBER>",
                }
            }
        }

    def test_a_summary_key_that_is_not_all_digits_is_scrubbed(self) -> None:
        payload = {
            "partialExecutionSummaries": {
                "DE00000000001234567890": {"units": 5},
                "order 12345678": {"units": 6},
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "partialExecutionSummaries": {
                "<IBAN>": {"units": 5},
                "order <ACCOUNT_NUMBER>": {"units": 6},
            }
        }

    def test_summaries_whose_keys_scrub_alike_both_survive(self) -> None:
        payload = {
            "partialExecutionSummaries": {
                "DE00000000001234567890": {"units": 5},
                "DE11111111111234567890": {"units": 6},
                "<IBAN> #2": {"units": 7},
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "partialExecutionSummaries": {
                "<IBAN>": {"units": 5},
                "<IBAN> #2": {"units": 6},
                "<IBAN> #2 #2": {"units": 7},
            }
        }

    def test_problem_detail_message_key_survives(self) -> None:
        payload = {"status": 400, "properties": {"messageKey": "ORDER_REJECTED"}}

        redacted = redact_json(payload)

        assert redacted == {
            "status": 400,
            "properties": {"messageKey": "ORDER_REJECTED"},
        }

    def test_an_unrecognised_member_of_the_extension_bag_is_masked(self) -> None:
        payload = {"properties": {"vendorHint": "see DE00000000001234567890"}}

        redacted = redact_json(payload)

        assert redacted == {"properties": {"vendorHint": "<REDACTED>"}}


class TestProblemDetailsInstance:
    """A problem body's ``instance`` is the request path, ids and all.

    The path embeds whatever identifiers the request addressed, and the
    filter cannot enumerate which segments those are, so the member is
    masked whole. ``title``, ``detail`` and ``messageKey`` still carry
    the diagnosis.
    """

    def test_instance_is_masked_with_no_fragment_of_the_path_left(self) -> None:
        redacted = redact_json(PROBLEM_BODY)

        assert redacted["instance"] == "<REQUEST_PATH>"
        assert "1234567890" not in json.dumps(redacted)

    def test_the_rest_of_the_problem_body_survives(self) -> None:
        redacted = redact_json(PROBLEM_BODY)

        assert redacted == {
            **PROBLEM_BODY,
            "detail": "<FREE_TEXT>",
            "instance": "<REQUEST_PATH>",
        }


class TestFailsClosed:
    """An unrecognised field is masked, not passed through.

    The skill is installed once and then runs against whatever SDK
    version the operator has. Passing unknown fields through would mean a
    field added after installation leaks by default, which is the failure
    mode this filter exists to prevent.
    """

    def test_unrecognised_field_is_masked(self) -> None:
        redacted = redact_json({"taxIdentificationNumber": "DE123456789"})

        assert redacted == {"taxIdentificationNumber": "<REDACTED>"}

    def test_free_text_detail_value_is_masked_by_its_key_sibling(self) -> None:
        """No model emits ``key`` any more, so it is unclassified and masked too."""
        payload = {"key": "Empfänger", "value": "Erika Mustermann", "type": "TEXT"}

        redacted = redact_json(payload)

        assert redacted == {
            "key": "<REDACTED>",
            "value": "<FREE_TEXT>",
            "type": "TEXT",
        }

    def test_priced_value_outside_a_detail_pair_survives(self) -> None:
        redacted = redact_json({"value": 1234.5, "currency": "EUR"})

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
        documents = [repopulate(document, SENTINEL) for document in corpus()]

        redacted = redact_json(documents)

        assert SENTINEL not in json.dumps(redacted)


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

        redacted = redact_json(payload)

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

        redacted = redact_json(payload)

        assert redacted == payload

    def test_mask_id_flag_forces_the_mask_on_an_unrecognised_shape(self) -> None:
        payload = {"id": "unknown-shape-1", "status": "OPEN"}

        redacted = redact_json(payload, "--mask-id")

        assert redacted == {"id": "<PORTFOLIO_ID>", "status": "OPEN"}


class TestIdentifierMasking:
    def test_iban_is_replaced_with_placeholder(self) -> None:
        redacted = redact_json({"iban": "DE00000000001234567890"})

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

        redacted = redact_json(payload)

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

        redacted = redact_json(payload)

        assert redacted == {
            "accountTransactionList": [
                {"accountDetails": {"iban": "<IBAN>"}, "amount": 150000}
            ]
        }


class TestKeptStringsAreShapeScrubbed:
    """A field judged safe can still quote an identifier.

    An asset name is text the vendor writes, and a list of reasons is no
    different, so every string the field-name rules keep is scrubbed by
    shape as well: the shapes the text path masks, without the epoch
    exemption, which is for labelled plain text only.
    """

    def test_identifiers_quoted_in_a_safe_listed_field_are_scrubbed(self) -> None:
        payload = {"assetName": f"Order 12345678 of request {TOKEN_ID} not found."}

        redacted = redact_json(payload)

        assert redacted == {
            "assetName": "Order <ACCOUNT_NUMBER> of request <UUID> not found."
        }

    def test_labelled_epoch_in_a_safe_listed_field_is_masked(self) -> None:
        redacted = redact_json({"assetName": "exp: 1767229200"})

        assert redacted == {"assetName": "exp: <ACCOUNT_NUMBER>"}

    def test_identifier_in_a_list_of_safe_listed_strings_is_scrubbed(self) -> None:
        payload = {"tradeableReasons": ["blocked for DE00000000001234567890"]}

        redacted = redact_json(payload)

        assert redacted == {"tradeableReasons": ["blocked for <IBAN>"]}

    def test_escape_codes_inside_a_string_do_not_hide_a_shape(self) -> None:
        payload = {"assetName": "account \x1b[1;36m12345678\x1b[0m blocked"}

        redacted = redact_json(payload)

        assert redacted == {"assetName": "account <ACCOUNT_NUMBER> blocked"}

    def test_eight_bit_escape_codes_inside_a_string_do_not_hide_a_shape(
        self,
    ) -> None:
        payload = {
            "assetName": (
                "account \x9b1;36m12345678\x9b0m blocked, see "
                "\x9d8;;https://example.invalid\x9c87654321\x9d8;;\x07"
            )
        }

        redacted = redact_json(payload)

        assert redacted == {
            "assetName": "account <ACCOUNT_NUMBER> blocked, see <ACCOUNT_NUMBER>"
        }

    def test_escape_codes_inside_a_key_do_not_hide_a_shape(self) -> None:
        payload = {
            "\x1b[1m12345678": "x",
            "partialExecutionSummaries": {"\x1b[1mDE00000000001234567890": {}},
        }

        redacted = redact_json(payload)

        assert redacted == {
            "<ACCOUNT_NUMBER>": "<REDACTED>",
            "partialExecutionSummaries": {"<IBAN>": {}},
        }

    @pytest.mark.parametrize("amount", ["12345678.90", "1.123456789", "-12345678,5"])
    def test_a_decimal_number_string_is_kept_whole(self, amount: str) -> None:
        redacted = redact_json({"price": amount, "currency": "EUR"})

        assert redacted == {"price": amount, "currency": "EUR"}

    @pytest.mark.parametrize("text", ["Konto 12345678.", "12345678", "1.2.12345678"])
    def test_digits_that_are_not_a_whole_decimal_are_still_masked(
        self, text: str
    ) -> None:
        redacted = redact_json({"assetName": text})

        assert "12345678" not in redacted["assetName"]

    def test_numbers_in_kept_fields_are_not_shape_scrubbed(self) -> None:
        redacted = redact_json({"units": 123456789, "price": 12345678.9})

        assert redacted == {"units": 123456789, "price": 12345678.9}


class TestVerbatimFields:
    """Scrubbing kept strings must not take what the agent needs to act.

    An order number and a request id are handed back to ``orders cancel``
    and ``cost-report estimate``, and compact dates are fourteen digits.
    The captured corpus, already redacted by the capture pipeline, shows
    which values that pipeline judged public; the filter must keep them.
    """

    def test_the_filter_keeps_every_string_the_capture_pipeline_kept(self) -> None:
        documents = corpus()

        redacted = redact_json(documents)

        assert public_strings(redacted) == public_strings(documents)

    def test_an_eight_digit_order_number_survives_so_the_agent_can_act(
        self,
    ) -> None:
        payload = {"number": "14929061", "status": "OPEN"}

        redacted = redact_json(payload)

        assert redacted == payload

    def test_every_field_with_a_rule_of_its_own_is_a_public_field(self) -> None:
        ruled = set(redact_module._VALUE_RULES) | set(redact_module._MAP_RULES)

        stray = sorted(ruled - redact_module.PUBLIC_FIELDS)

        assert not stray, f"rules for fields that are not public: {stray}"

    @pytest.mark.parametrize(
        "payload",
        [
            {"number": "Erika 12345678"},
            {"tradeDate": "date 12345678"},
            {"valueDate": "12345678 87654321"},
            {"exanteRequestid": f"request {TOKEN_ID}"},
        ],
    )
    def test_a_verbatim_field_out_of_its_shape_is_shape_scrubbed(
        self, payload: dict[str, str]
    ) -> None:
        redacted = redact_json(payload)

        assert "12345678" not in json.dumps(redacted)
        assert TOKEN_ID not in json.dumps(redacted)

    def test_a_request_id_of_uuid_shape_survives(self) -> None:
        payload = {"exanteRequestid": TOKEN_ID.upper()}

        assert redact_json(payload) == payload


class TestExtensionBag:
    """A problem body's ``properties`` bag is judged by member name.

    Its members are vendor-defined, so only those the SDK reads out of it
    are kept; a name masked anywhere is masked here, and a name public
    elsewhere earns nothing.
    """

    def test_sensitive_members_are_masked_by_name(self) -> None:
        payload = {
            "properties": {
                "customerName": "Erika Mustermann",
                "refresh_token": "made-up-refresh-value",
                "accountNumber": "1234567",
                "holders": ["Erika Mustermann", "Max Mustermann"],
                "name": "Erika Mustermann",
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "properties": {
                "customerName": "<CUSTOMER_NAME>",
                "refresh_token": "<TOKEN>",
                "accountNumber": "<ACCOUNT_NUMBER>",
                "holders": "<REDACTED>",
                "name": "<REDACTED>",
            }
        }

    def test_message_key_and_violations_survive(self) -> None:
        payload = {
            "status": 400,
            "properties": {
                "messageKey": "ORDER_REJECTED",
                "violations": [{"attribute": "units", "message": "must be positive"}],
            },
        }

        redacted = redact_json(payload)

        assert redacted == {
            "status": 400,
            "properties": {
                "messageKey": "ORDER_REJECTED",
                "violations": [{"attribute": "units", "message": "<FREE_TEXT>"}],
            },
        }

    def test_violation_member_names_at_bag_level_are_masked(self) -> None:
        payload = {"properties": {"message": "Erika", "attribute": "lastName"}}

        redacted = redact_json(payload)

        assert redacted == {
            "properties": {"message": "<FREE_TEXT>", "attribute": "<REDACTED>"}
        }

    def test_violations_nested_inside_a_violation_are_masked(self) -> None:
        payload = {
            "properties": {
                "violations": [
                    {
                        "attribute": "units",
                        "violations": [{"attribute": "x", "message": "Erika"}],
                        "holder": "Erika",
                    }
                ]
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "properties": {
                "violations": [
                    {
                        "attribute": "units",
                        "violations": "<REDACTED>",
                        "holder": "<REDACTED>",
                    }
                ]
            }
        }

    def test_a_message_key_that_is_not_a_string_is_masked(self) -> None:
        payload = {"properties": {"messageKey": ["Erika", "Mustermann"]}}

        redacted = redact_json(payload)

        assert redacted == {"properties": {"messageKey": "<REDACTED>"}}

    def test_violation_members_of_the_wrong_type_are_masked(self) -> None:
        payload = {
            "properties": {
                "violations": [
                    {"attribute": {"name": "Erika"}, "message": ["Erika"]},
                    "Erika",
                ]
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "properties": {
                "violations": [
                    {"attribute": "<REDACTED>", "message": "<FREE_TEXT>"},
                    "<REDACTED>",
                ]
            }
        }

    def test_a_violation_message_is_masked_whole(self) -> None:
        payload = {
            "properties": {
                "violations": [
                    {"attribute": "iban", "message": "DE00000000001234567890"}
                ]
            }
        }

        redacted = redact_json(payload)

        assert redacted == {
            "properties": {
                "violations": [{"attribute": "iban", "message": "<FREE_TEXT>"}]
            }
        }


class TestFreeFormErrorText:
    """A problem body's prose can quote what was submitted.

    A validation message may repeat the rejected value — a holder's name,
    a seven-digit account number — and no shape catches either, so
    ``detail`` and a violation's ``message`` are masked whole. What stays
    is what diagnoses without quoting: the status, ``messageKey``, a
    ``title`` that is a standard HTTP reason phrase, and an ``attribute``
    made only of wire names.
    """

    def test_a_name_and_a_short_identifier_stay_out_of_error_output(self) -> None:
        payload = {
            "type": "about:blank",
            "title": "Erika Mustermann 1234567",
            "status": 400,
            "detail": "Order for Erika Mustermann on account 1234567 rejected.",
            "properties": {
                "messageKey": "ORDER_REJECTED",
                "violations": [
                    {
                        "attribute": "Mustermann",
                        "message": "1234567 is not owned by Erika Mustermann",
                    }
                ],
            },
        }

        printed = json.dumps(redact_json(payload))

        for leak in ("Erika", "Mustermann", "1234567"):
            assert leak not in printed
        assert "ORDER_REJECTED" in printed

    # RFC 9110 renamed these four; a server may send either wording, and
    # the filter must keep both whichever Python runs it.
    @pytest.mark.parametrize(
        ("status", "title"),
        [
            (404, "Not Found"),
            (413, "Request Entity Too Large"),
            (413, "Content Too Large"),
            (414, "Request-URI Too Long"),
            (414, "URI Too Long"),
            (416, "Requested Range Not Satisfiable"),
            (416, "Range Not Satisfiable"),
            (422, "Unprocessable Entity"),
            (422, "Unprocessable Content"),
        ],
    )
    def test_a_standard_reason_phrase_title_survives(
        self, status: int, title: str
    ) -> None:
        redacted = redact_json({"title": title, "status": status})

        assert redacted == {"title": title, "status": status}

    def test_any_other_title_is_masked(self) -> None:
        redacted = redact_json({"title": "Rejected for Erika", "status": 400})

        assert redacted == {"title": "<FREE_TEXT>", "status": 400}

    @pytest.mark.parametrize(
        "attribute", ["units", "orderData.limit", "orderData.models[0].limit"]
    )
    def test_an_attribute_made_of_wire_names_survives(self, attribute: str) -> None:
        payload = {"properties": {"violations": [{"attribute": attribute}]}}

        redacted = redact_json(payload)

        assert redacted == payload

    @pytest.mark.parametrize("attribute", ["erika", "units 1234567", "orderData..x"])
    def test_an_attribute_not_made_of_wire_names_is_masked(
        self, attribute: str
    ) -> None:
        payload = {"properties": {"violations": [{"attribute": attribute}]}}

        redacted = redact_json(payload)

        assert redacted == {"properties": {"violations": [{"attribute": "<REDACTED>"}]}}


class TestKeysAndKeylessValues:
    """A key can be data, and a value can arrive with no key at all."""

    def test_a_top_level_array_of_scalars_is_masked(self) -> None:
        payload = ["Erika Mustermann", 12345678, "DE00000000001234567890", True]

        redacted = redact_json(payload)

        assert redacted == ["<REDACTED>", "<REDACTED>", "<REDACTED>", "<REDACTED>"]

    def test_a_top_level_scalar_is_masked(self) -> None:
        redacted = redact_json("Erika Mustermann")

        assert redacted == "<REDACTED>"

    def test_identifier_shaped_keys_are_scrubbed(self) -> None:
        payload = {
            "DE00000000001234567890": "x",
            "status": "OPEN",
            "properties": {"12345678": "y"},
        }

        redacted = redact_json(payload)

        assert redacted == {
            "<IBAN>": "<REDACTED>",
            "status": "OPEN",
            "properties": {"<ACCOUNT_NUMBER>": "<REDACTED>"},
        }

    def test_keys_that_scrub_alike_merge_into_one_masked_entry(self) -> None:
        payload = {"12345678": "Erika", "87654321": "Max", "status": "OPEN"}

        redacted = redact_json(payload)

        assert redacted == {"<ACCOUNT_NUMBER>": "<REDACTED>", "status": "OPEN"}

    def test_no_classified_wire_name_has_an_identifier_shape(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        for name in OPERATOR_IDENTIFIERS:
            monkeypatch.delenv(name, raising=False)
        names = (
            set(redact_module.PLACEHOLDERS)
            | redact_module.PUBLIC_FIELDS
            | set(redact_module._PROPERTIES_SCHEMA)
            | set(redact_module._VIOLATION_SCHEMA)
        )

        shaped = sorted(
            name
            for name in names
            if redact_module.scrub_text(name, keep_epochs=False) != name
        )

        assert not shaped, f"wire names the key scrub would rewrite: {shaped}"
