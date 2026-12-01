"""The ``--text`` path: plain text scrubbed by shape, embedded JSON by name."""

from __future__ import annotations

import json
import re

from tests.skill_redactor._support import (
    TOKEN_ID,
    redact_module,
    run_filter,
)


class TestNonJsonFallback:
    """Some commands print text whatever ``-o`` says.

    ``auth status`` and ``auth list`` output is not JSON, so ``--text``
    scrubs it by shape and passes it through.
    """

    def test_iban_shaped_token_in_plain_text_is_scrubbed(self) -> None:
        result = run_filter(
            "Transfer to DE00000000001234567890 was declined.\n", "--text"
        )

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "Transfer to <IBAN> was declined.\n"

    def test_non_ascii_plain_text_survives_a_hostile_child_locale(self) -> None:
        """The filter reads and writes UTF-8 whatever codec the child's locale picks.

        ``PYTHONIOENCODING`` stands in for the Windows runner, where the
        child's stdio codec is cp1252 rather than UTF-8. Reading stdin
        through the locale's codec fails outright on the first non-ASCII
        byte, which on the plain-text path is an operator's own error text.
        """
        result = run_filter(
            "Uberweisung an M\u00fcller \u2014 DE00000000001234567890.\n",
            "--text",
            env={"PYTHONIOENCODING": "ascii"},
        )

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "Uberweisung an M\u00fcller \u2014 <IBAN>.\n"

    def test_empty_input_produces_empty_output_without_failing(self) -> None:
        result = run_filter("")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == ""

    def test_operator_supplied_portfolio_id_is_scrubbed_verbatim(self) -> None:
        result = run_filter(
            "No portfolio with id pf-abc-1 found.\n",
            "--text",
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
        result = run_filter("id: 3f2a9c1e-5b7d-4e0a-9c3b-1d2e3f4a5b6c\n", "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == "id: <UUID>\n"

    def test_upper_case_uuid_is_masked_whole(self) -> None:
        result = run_filter("id: 3F2A9C1E-5B7D-4E0A-9C3B-1D2E3F4A5B6C\n", "--text")

        assert result.stdout == "id: <UUID>\n"

    def test_all_digit_uuid_is_not_split_by_the_digit_run_rule(self) -> None:
        result = run_filter("id: 11111111-2222-3333-4444-555555555555\n", "--text")

        assert result.stdout == "id: <UUID>\n"

    def test_uuid_is_masked_whole_when_an_exported_literal_overlaps_it(self) -> None:
        result = run_filter(
            f"id: {TOKEN_ID}\n",
            "--text",
            env={"SMARTBROKER_ACCOUNT": TOKEN_ID.rsplit("-", 1)[1]},
        )

        assert result.stdout == "id: <UUID>\n"

    def test_unlabelled_long_digit_run_is_still_masked(self) -> None:
        result = run_filter("issued 1767225600 by the server\n", "--text")

        assert result.stdout == "issued <ACCOUNT_NUMBER> by the server\n"


class TestTextShapesFailClosed:
    """A matched shape is masked unless it is the one shape meant to survive.

    A shape added without a placeholder would otherwise print what it
    matched — and, matched first, shadow the digit-run rule as well.
    """

    def test_a_shape_without_a_placeholder_is_masked(self) -> None:
        match = re.fullmatch(r"(?P<unregistered>\d{8,})", "1234567890")
        assert match is not None

        assert redact_module._placeholder_for(match) == "<REDACTED>"

    def test_the_labelled_epoch_is_the_shape_kept_as_matched(self) -> None:
        match = re.fullmatch(r"(?P<epoch>exp: \d{10})", "exp: 1767229200")
        assert match is not None

        assert redact_module._placeholder_for(match) == "exp: 1767229200"


class TestTwoFactorCommandOutput:
    """What earlier releases' ``sbplus auth 2fa`` printed is text.

    An installed filter outlives the SDK version it shipped with, so it
    still meets that output: the token id must not reach the agent, but
    the epochs beside it are not identifiers.
    """

    def test_create_output_masks_the_token_id(self) -> None:
        result = run_filter(f"id: {TOKEN_ID}\nstatus: PENDING\n", "--text")

        assert result.stdout == "id: <UUID>\nstatus: PENDING\n"

    def test_status_table_masks_the_id_and_keeps_the_epochs(self) -> None:
        rows = (
            "\u2502 2FA id             \u2502 {id} \u2502\n"
            "\u2502 2FA status         \u2502 APPROVED   \u2502\n"
            "\u2502 2FA iat            \u2502 1767225600 \u2502\n"
            "\u2502 2FA exp            \u2502 1767229200 \u2502\n"
        )

        result = run_filter(rows.format(id=TOKEN_ID), "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == rows.format(id="<UUID>")

    def test_refresh_output_keeps_the_new_expiry(self) -> None:
        result = run_filter("Refreshed. New expiry: 1767229200\n", "--text")

        assert result.stdout == "Refreshed. New expiry: 1767229200\n"

    def test_a_run_longer_than_an_epoch_after_a_label_stays_masked(self) -> None:
        result = run_filter("exp: 1767229200123\n", "--text")

        assert result.stdout == "exp: <ACCOUNT_NUMBER>\n"

    def test_a_label_and_digits_on_separate_lines_stay_masked(self) -> None:
        result = run_filter("exp:\n1767229200\n", "--text")

        assert result.stdout == "exp:\n<ACCOUNT_NUMBER>\n"

    def test_a_label_as_a_path_segment_does_not_exempt_the_next_one(self) -> None:
        result = run_filter("GET /tokens/expiry/1767229200 failed\n", "--text")

        assert result.stdout == "GET /tokens/expiry/<ACCOUNT_NUMBER> failed\n"


class TestEmbeddedJsonInText:
    """Text mode still judges the JSON objects it finds by field name.

    A warning line before a document makes the whole input text, but the
    document inside it has field names, and a short account number or a
    name in it has no shape the text path could catch.
    """

    def test_an_object_after_a_warning_line_is_judged_by_field_name(self) -> None:
        payload = (
            "Warning: retry\n"
            '{"firstName":"Erika","accountNumber":"1234567",'
            '"iban":"DE00 0000 0000 1234 5678 90"}'
        )

        result = run_filter(payload, "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        for value in ("Erika", "1234567", "5678"):
            assert value not in result.stdout

    def test_the_embedded_object_is_replaced_by_its_redacted_line(self) -> None:
        document = {"firstName": "Erika", "status": "OPEN"}
        payload = f"before 12345678\n{json.dumps(document, indent=2)}\nafter\n"

        result = run_filter(payload, "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == (
            "before <ACCOUNT_NUMBER>\n"
            + json.dumps({"firstName": "<CUSTOMER_NAME>", "status": "OPEN"})
            + "\nafter\n"
        )

    def test_objects_inside_an_array_in_text_are_judged(self) -> None:
        payload = 'rows: [{"lastName": "Mustermann"}, {"status": "OPEN"}] done\n'

        result = run_filter(payload, "--text")

        assert result.stdout == (
            'rows: [{"lastName": "<CUSTOMER_NAME>"}, {"status": "OPEN"}] done\n'
        )

    def test_bare_bracketed_numbers_in_text_are_left_alone(self) -> None:
        payload = "HTTP [404] after {retry} and {} ok\n"

        result = run_filter(payload, "--text")

        assert result.stdout == payload
