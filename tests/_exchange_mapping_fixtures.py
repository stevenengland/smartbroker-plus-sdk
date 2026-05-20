"""Shared wire-shape builders for the exchange-mapping test suites.

A single definition of the ``ExchangeMapping`` entry/list wire shape, consumed
by the model, resource, and CLI tests so a field rename or alias change touches
one file instead of three.
"""

from __future__ import annotations

from smartbroker_plus_sdk import ExchangeMapping, ExchangeMappingList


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


def make_entry(
    coperitus: str = "NAD",
    ariva: str = "NASDAQ",
    name: str = "NASDAQ (US)",
) -> ExchangeMapping:
    """Return a typed ``ExchangeMapping`` parsed from the wire shape."""
    return ExchangeMapping.model_validate(entry_json(coperitus, ariva, name))


def make_list(*entries: ExchangeMapping) -> ExchangeMappingList:
    """Return a typed ``ExchangeMappingList`` wrapping *entries*."""
    return ExchangeMappingList.model_validate(
        {"exchangeMappingEntries": [item.model_dump(by_alias=True) for item in entries]}
    )
