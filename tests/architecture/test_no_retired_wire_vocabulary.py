"""Architecture invariant: the retired wire vocabulary is never named again.

The vendor folded the second factor into the login, so the SDK no longer
sends the two-factor header or calls the token or transaction service. A
partial revert — one header restored, one stub route left behind — would
put that wire shape back without failing any endpoint assertion, so the
whole source and test tree is scanned for it instead. Header names are case-insensitive on
the wire, so the scan is too.

Every needle is assembled from segments so that this guard does not match
itself.

The wire-log redactor is the one place allowed to name the header: masking
a value that a custom integration or an upstream still sends needs its
name, and naming it there sends nothing. That the SDK's own requests carry
only ``Authorization`` is asserted against the requests themselves in
``tests/resources/test_client.py``.
"""

import pathlib

import pytest

_ROOT = pathlib.Path(__file__).parents[2]
_SCANNED = ("src", "tests")
_RETIRED_HEADER = "-".join(("X", "2FA", "TOKEN"))
_RETIRED_VOCABULARY = (
    _RETIRED_HEADER,
    "/{0}/".format("-".join(("token", "service"))),
    "/{0}/".format("-".join(("transaction", "service"))),
)


_REDACTOR = pathlib.Path("src/smartbroker_plus_sdk/_transport/_log_formatting.py")
_ALLOWED = {_RETIRED_HEADER: frozenset((_REDACTOR,))}


def _sources() -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    for directory in _SCANNED:
        found.extend(
            path
            for path in sorted((_ROOT / directory).rglob("*"))
            if path.is_file() and path.suffix in {".py", ".md"}
        )
    return found


def _names(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


@pytest.mark.parametrize("needle", _RETIRED_VOCABULARY)
def test_no_source_or_test_file_names_the_retired_vocabulary(needle: str) -> None:
    allowed = _ALLOWED.get(needle, frozenset())
    offenders = [
        str(path.relative_to(_ROOT))
        for path in _sources()
        if path.relative_to(_ROOT) not in allowed
        and _names(path.read_text(encoding="utf-8"), needle)
    ]
    assert not offenders, (
        f"the retired wire vocabulary {needle!r} is named in: {offenders}. "
        "The second factor is part of the login; no request carries it."
    )


@pytest.mark.parametrize("needle", _RETIRED_VOCABULARY)
def test_the_guard_detects_the_retired_vocabulary(needle: str) -> None:
    """A guard that cannot fail is not a guard."""
    assert _names(f"POST https://api.example{needle.lower()}api/v1", needle)


def test_the_redactor_exemption_names_a_real_file() -> None:
    """An exemption for a moved or renamed file would silently widen nothing."""
    assert (_ROOT / _REDACTOR).is_file()
