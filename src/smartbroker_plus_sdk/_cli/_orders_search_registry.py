"""Curated key registry for the ``orders search`` command.

Maps each searchable key to the ``Order`` field it targets, its value
type, the operators it accepts, and whether the key can be pushed down
to the list endpoint as a server-side filter.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Optional

_EQUALITY = "="
_SUBSTRING = "~"
_GTE = ">="
_LTE = "<="


class SearchKeyType(str, Enum):
    """Value type of a searchable key, which decides its operator set."""

    TEXT = "text"
    NUMERIC = "numeric"
    DATE = "date"
    ENUM = "enum"


_OPERATORS_BY_TYPE = MappingProxyType(
    {
        SearchKeyType.TEXT: (_EQUALITY, _SUBSTRING),
        SearchKeyType.NUMERIC: (_EQUALITY, _GTE, _LTE),
        SearchKeyType.DATE: (_EQUALITY, _GTE, _LTE),
        SearchKeyType.ENUM: (_EQUALITY,),
    }
)


@dataclass(frozen=True)
class SearchKeySpec:
    """Describes one searchable key.

    Args:
        field: The ``Order`` model attribute this key reads.
        key_type: Value type, which determines the allowed operators.
        pushdown: Whether the key maps to a server-side list filter.
    """

    field: str
    key_type: SearchKeyType
    pushdown: bool

    @property
    def allowed_operators(self) -> tuple[str, ...]:
        """Operators valid for this key's value type."""
        return _OPERATORS_BY_TYPE[self.key_type]

    def allows(self, operator: str) -> bool:
        """Report whether ``operator`` is valid for this key."""
        return operator in self.allowed_operators


SEARCH_KEYS: MappingProxyType[str, SearchKeySpec] = MappingProxyType(
    {
        "id": SearchKeySpec("id", SearchKeyType.NUMERIC, pushdown=False),
        "number": SearchKeySpec("number", SearchKeyType.TEXT, pushdown=True),
        "isin": SearchKeySpec("isin", SearchKeyType.TEXT, pushdown=True),
        "asset_name": SearchKeySpec("asset_name", SearchKeyType.TEXT, pushdown=False),
        "exchange": SearchKeySpec("exchange", SearchKeyType.TEXT, pushdown=True),
        "status": SearchKeySpec("status", SearchKeyType.ENUM, pushdown=True),
        "direction": SearchKeySpec("direction", SearchKeyType.ENUM, pushdown=True),
        "model": SearchKeySpec("model", SearchKeyType.ENUM, pushdown=False),
        "units": SearchKeySpec("units", SearchKeyType.NUMERIC, pushdown=False),
        "creation_date_time": SearchKeySpec(
            "creation_date_time", SearchKeyType.DATE, pushdown=True
        ),
    }
)


def search_key(name: str) -> Optional[SearchKeySpec]:
    """Look up a search key spec by name, or ``None`` when unknown."""
    return SEARCH_KEYS.get(name)
