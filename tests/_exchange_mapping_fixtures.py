"""Shared wire-shape builders for the exchange-mapping test suites.

A single definition of the ``ExchangeMapping`` entry/list wire shape, consumed
by the model, resource, and CLI tests so a field rename or alias change touches
one file instead of three.
"""

from __future__ import annotations


def entry_json(
    coperitus: str = "NAD",
    ariva: str = "NASDAQ",
    name: str = "NASDAQ (US)",
) -> dict[str, object]:
    """Return one exchange-mapping entry in vendor (camelCase) wire form."""
    return {"coperitusNaming": coperitus, "arivaNaming": ariva, "name": name}


def list_json(*entries: dict[str, object]) -> dict[str, object]:
    """Return an exchange-mapping list payload, defaulting to a single entry."""
    payload = list(entries) if entries else [entry_json()]
    return {"exchangeMappingEntries": payload}
