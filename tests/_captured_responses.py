"""Read wire bodies out of the committed sandbox response corpus.

``docs/api_official/captured_responses/`` is the observed-reality record of
what the vendor answers (see its ``README.md``). Tests that need a realistic
body for a :class:`tests._fake_broker.FakeBroker` route load it from there
rather than inventing one::

    body = captured_response("limit/sell/GET_modification-properties.json")
    broker.on("GET", f"{B2B}/portfolios/{{id}}/orders/{{order}}/...", json=body)

Every call returns a fresh copy, so a test may mutate what it gets.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CORPUS = Path(__file__).resolve().parents[1] / "docs/api_official/captured_responses"
"""Root of the committed corpus."""


def captured_response(relative: str) -> Any:
    """Decode one corpus file.

    Args:
        relative: Path below the corpus root, e.g.
            ``"quote/buy/POST_calculate.json"``.

    Returns:
        The decoded JSON body.
    """
    return json.loads((CORPUS / relative).read_text(encoding="utf-8"))


def carries(rendered: Any, wire: Any) -> bool:
    """Whether ``rendered`` holds every value of ``wire``, recursively.

    The CLI's JSON output is the SDK model dumped by alias, so it repeats the
    wire body and adds ``null`` for each optional field the vendor omitted.
    This compares what the vendor sent and ignores those additions.

    Args:
        rendered: Decoded CLI output.
        wire: The body the fake broker answered with.

    Returns:
        True when every key of every object in ``wire`` is present in
        ``rendered`` with an equal value; lists must match element-wise.
    """
    if isinstance(wire, dict):
        return isinstance(rendered, dict) and all(
            key in rendered and carries(rendered[key], wire_value)
            for key, wire_value in wire.items()
        )
    if isinstance(wire, list):
        return (
            isinstance(rendered, list)
            and len(rendered) == len(wire)
            and all(map(carries, rendered, wire))
        )
    return bool(rendered == wire)
