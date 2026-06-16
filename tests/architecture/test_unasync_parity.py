"""Architecture invariant: every async source has a zero-diff generated twin."""

import pathlib

from tools import unasync

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"
_HEADER_FIRST_LINE = "# GENERATED FROM"


def _async_sources() -> list[pathlib.Path]:
    return sorted(_SRC_ROOT.rglob("_*_async.py"))


class TestUnasyncParity:
    def test_every_async_source_has_a_current_generated_twin(self) -> None:
        violations: list[str] = []
        for source in _async_sources():
            twin = source.with_name(source.name.replace("_async.py", ".py"))
            if not twin.exists():
                violations.append(f"{twin}: missing generated twin")
                continue
            twin_text = twin.read_text(encoding="utf-8")
            if not twin_text.startswith(_HEADER_FIRST_LINE):
                violations.append(f"{twin}: missing GENERATED header marker")
            expected = unasync.render_sync(
                source.read_text(encoding="utf-8"), source.name
            )
            if twin_text != expected:
                violations.append(f"{twin}: stale — re-run `python tools/unasync.py`")
        assert not violations, "\n".join(["Unasync parity violations:", *violations])

    def test_no_generated_twin_leaks_async_wording(self) -> None:
        leaks: list[str] = []
        for source in _async_sources():
            twin = source.with_name(source.name.replace("_async.py", ".py"))
            if not twin.exists():
                continue
            if "Async" in twin.read_text(encoding="utf-8"):
                leaks.append(str(twin))
        assert not leaks, "\n".join(
            [
                "Generated sync twins must not contain 'Async'. The token map "
                "only rewrites identifiers, so a missing TOKEN_REPLACEMENTS "
                "entry or an un-neutralized docstring leaks async wording into "
                "the sync twin (parity stays green because the source carries "
                "it too). Fix the source, then re-run `python tools/unasync.py`:",
                *leaks,
            ]
        )
