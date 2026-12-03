"""Input framing: refusal, usage errors, colour codes and concatenation."""

from __future__ import annotations

import json

import pytest

from tests.skill_redactor._support import (
    BOM,
    COLOURED_ERROR,
    EX_DATAERR,
    EX_USAGE,
    coloured_json,
    run_filter,
)


def _nested(depth: int, shape: str) -> str:
    """JSON ``depth`` containers deep: objects around a number, or bare lists."""
    if shape == "list":
        return f"{'[' * depth}{']' * depth}"
    opening = '{"a":' * depth
    closing = "}" * depth
    return f"{opening}1{closing}"


class TestInputThatIsNotJson:
    """Input that is not JSON is refused, not guessed at.

    Without ``--text`` the filter has no field names to judge by, so it
    prints a notice in place of the input and exits 65: a stray line
    before the JSON, or text piped in by mistake, must never reach the
    transcript scrubbed only by shape.
    """

    def test_plain_text_is_refused_with_only_a_notice(self) -> None:
        payload = "Erika Mustermann holds portfolio 12345678.\n"
        size = len(payload.encode("utf-8"))

        result = run_filter(payload)

        assert result.returncode == EX_DATAERR
        assert result.stdout == f"<UNPARSEABLE {size} bytes>\n"
        assert "--text" in result.stderr

    def test_the_refusal_hint_quotes_none_of_the_input(self) -> None:
        payload = "Erika Mustermann holds portfolio 12345678.\n"

        result = run_filter(payload)

        assert result.returncode == EX_DATAERR
        for word in ("Erika", "Mustermann", "12345678", "holds"):
            assert word not in result.stderr

    def test_the_refusal_hint_names_only_the_documented_text_uses(self) -> None:
        result = run_filter("not json\n")

        assert "auth status" in result.stderr
        assert "auth list" in result.stderr
        assert "a command that prints text" not in result.stderr
        assert "stderr" not in result.stderr

    def test_deeply_nested_input_is_refused_without_a_traceback(self) -> None:
        payload = "[" * 100000 + "]" * 100000

        result = run_filter(payload)

        assert result.returncode == EX_DATAERR
        assert result.stdout == f"<UNPARSEABLE {len(payload)} bytes>\n"
        assert "Traceback" not in result.stderr

    def test_deeply_nested_input_is_refused_in_text_mode_too(self) -> None:
        opening = '{"a":' * 100001
        closing = "}" * 100001
        payload = f"note {opening}1{closing}"

        result = run_filter(payload, "--text")

        assert result.returncode == EX_DATAERR
        assert result.stdout == f"<UNPARSEABLE {len(payload)} bytes>\n"
        assert "Traceback" not in result.stderr

    def test_moderately_nested_json_is_refused_rather_than_crashing(self) -> None:
        opening = '{"items":' * 900
        closing = "}" * 900
        payload = f"{opening}1{closing}"

        result = run_filter(payload)

        assert result.returncode == EX_DATAERR
        assert "Traceback" not in result.stderr

    # How deep the json module parses depends on the interpreter and its
    # stack, so the limit is the filter's own: every Python parses 65
    # levels, and every one must refuse them.
    @pytest.mark.parametrize(
        ("shape", "prefix", "args"),
        [
            ("object", "", ()),
            ("object", "", ("--text",)),
            ("object", "note ", ("--text",)),
            ("list", "", ()),
            ("list", "", ("--text",)),
        ],
        ids=["object", "object-text", "object-in-text", "list", "list-text"],
    )
    def test_json_nested_past_the_limit_is_refused(
        self, shape: str, prefix: str, args: tuple[str, ...]
    ) -> None:
        payload = f"{prefix}{_nested(65, shape)}"

        result = run_filter(payload, *args)

        assert result.returncode == EX_DATAERR
        assert result.stdout == f"<UNPARSEABLE {len(payload)} bytes>\n"
        assert "nested too deeply" in result.stderr

    def test_json_nested_to_the_limit_is_read(self) -> None:
        result = run_filter(_nested(64, "object"))

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == {"a": "<REDACTED>"}

    def test_a_list_nested_to_the_limit_is_read(self) -> None:
        payload = _nested(64, "list")

        result = run_filter(payload)

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == json.loads(payload)

    def test_an_unknown_flag_exits_with_the_usage_code(self) -> None:
        result = run_filter("{}", "--no-such-flag")

        assert result.returncode == EX_USAGE
        assert "Traceback" not in result.stderr

    def test_a_leading_byte_order_mark_is_not_refused(self) -> None:
        result = run_filter(BOM + json.dumps({"status": "OPEN", "firstName": "Erika"}))

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == {
            "status": "OPEN",
            "firstName": "<CUSTOMER_NAME>",
        }

    def test_json_after_a_stray_line_is_refused_whole(self) -> None:
        document = json.dumps({"firstName": "Erika", "accountNumber": "1234567"})

        result = run_filter(f"retrying after a timeout\n{document}\n")

        assert result.returncode == EX_DATAERR
        assert result.stdout.startswith("<UNPARSEABLE ")
        assert "Erika" not in result.stdout
        assert "1234567" not in result.stdout

    def test_the_text_flag_still_judges_json_by_field_name(self) -> None:
        payload = {"firstName": "Erika", "accountNumber": "1234567", "status": "OPEN"}

        result = run_filter(json.dumps(payload), "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == {
            "firstName": "<CUSTOMER_NAME>",
            "accountNumber": "<ACCOUNT_NUMBER>",
            "status": "OPEN",
        }


class TestColourAndConcatenation:
    """What reaches the filter is not always one plain JSON document.

    Rich colours the CLI's output when ``FORCE_COLOR`` is set, even on a
    pipe, and its highlighter puts an escape code right before a number or
    a UUID, where it hides the word boundary a shape needs. Two documents
    can also share one stream. Each must still be judged by field name.
    """

    def test_coloured_json_is_judged_by_field_name(self) -> None:
        payload = {
            "firstName": "Erika",
            "accountNumber": "1234567",
            "status": "OPEN",
            "units": 12,
        }
        coloured = coloured_json(payload)
        assert "\x1b[" in coloured

        result = run_filter(coloured)

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == {
            "firstName": "<CUSTOMER_NAME>",
            "accountNumber": "<ACCOUNT_NUMBER>",
            "status": "OPEN",
            "units": 12,
        }

    def test_coloured_text_has_its_highlighted_shapes_masked(self) -> None:
        result = run_filter(COLOURED_ERROR, "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == (
            "No portfolio with id <ACCOUNT_NUMBER> found, request <UUID>.\n"
        )

    def test_eight_bit_escape_codes_in_text_do_not_hide_a_shape(self) -> None:
        payload = (
            "No portfolio with id \x9b1;36m12345678\x9b0m found, see "
            "\x9d8;;https://example.invalid\x0787654321\x9d8;;\x9c.\n"
        )

        result = run_filter(payload, "--text")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == (
            "No portfolio with id <ACCOUNT_NUMBER> found, see <ACCOUNT_NUMBER>.\n"
        )

    def test_eight_bit_escape_codes_around_json_are_stripped(self) -> None:
        payload = '\x9b1m{"firstName": \x9b32m"Erika"\x9b0m}\x9b0m\n'

        result = run_filter(payload)

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert json.loads(result.stdout) == {"firstName": "<CUSTOMER_NAME>"}

    def test_concatenated_documents_are_each_redacted(self) -> None:
        first = {"firstName": "Erika", "status": "OPEN"}
        second = {"iban": "DE00000000001234567890", "currency": "EUR"}

        result = run_filter(f"{json.dumps(first)}\n{json.dumps(second)}\n")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == (
            json.dumps({"firstName": "<CUSTOMER_NAME>", "status": "OPEN"}, indent=2)
            + "\n"
            + json.dumps({"iban": "<IBAN>", "currency": "EUR"}, indent=2)
            + "\n"
        )

    def test_a_document_followed_by_text_is_refused_whole(self) -> None:
        document = json.dumps({"status": "OPEN"})

        payload = f"{document}\nErika Mustermann 12345678\n"

        result = run_filter(payload)

        assert result.returncode == EX_DATAERR
        assert result.stdout == f"<UNPARSEABLE {len(payload.encode('utf-8'))} bytes>\n"

    def test_only_escape_codes_and_whitespace_print_nothing(self) -> None:
        result = run_filter("\x1b[0m\n  \n")

        assert result.returncode == 0, f"stderr={result.stderr!r}"
        assert result.stdout == ""
