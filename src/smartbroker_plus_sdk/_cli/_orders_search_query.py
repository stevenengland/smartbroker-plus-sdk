"""Pure, I/O-free parser for ``orders search`` query tokens.

Turns repeatable ``key<op>value`` tokens into a :class:`SearchPlan`:
an :class:`OrderListFilters` carrying the server-pushdown keys, plus a
list of client-side predicates over :class:`Order` for the rest.

The parser performs no I/O and never touches the network. Every usage
error is raised as :class:`typer.BadParameter` so the CLI reports it
consistently with other argument-validation failures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Callable, Optional, TypeVar

import typer

from smartbroker_plus_sdk._cli._orders_search_registry import (
    SearchKeySpec,
    SearchKeyType,
    search_key,
)
from smartbroker_plus_sdk._models._common import (
    OrderDirection,
    OrderDirectionFilter,
    OrderModel,
    OrderState,
)
from smartbroker_plus_sdk._models._orders import Order
from smartbroker_plus_sdk._resources._orders_requests import OrderListFilters

_GTE = ">="
_LTE = "<="
_EQUALITY = "="
_SUBSTRING = "~"
_OPERATORS = (_GTE, _LTE, _EQUALITY, _SUBSTRING)

OrderPredicate = Callable[[Order], bool]

_EnumT = TypeVar("_EnumT", bound=Enum)


@dataclass(frozen=True)
class SearchPlan:
    """The parsed outcome of a search query.

    Args:
        server_filters: Pushdown keys mapped onto the list endpoint.
        predicates: Client-side checks applied after fetching; an order
            matches the query only when every predicate accepts it.
    """

    server_filters: OrderListFilters
    predicates: list[OrderPredicate] = field(default_factory=list)


@dataclass
class _Clause:
    """One parsed ``key<op>value`` token."""

    key: str
    spec: SearchKeySpec
    operator: str
    raw_value: str


def parse_search_query(tokens: list[str]) -> SearchPlan:
    """Parse search tokens into a :class:`SearchPlan`.

    Args:
        tokens: Repeatable ``key<op>value`` strings, combined with AND.

    Returns:
        A plan with server pushdown filters and client predicates.

    Raises:
        typer.BadParameter: On an unknown key, a disallowed operator, a
            malformed token, a repeated key, or an unparseable value.
    """
    clauses = [_parse_token(token) for token in tokens]
    _reject_repeated_keys(clauses)

    server = _ServerFilterBuilder()
    predicates: list[OrderPredicate] = []
    for clause in clauses:
        if clause.spec.pushdown:
            server.add(clause)
        else:
            predicates.append(_build_predicate(clause))

    return SearchPlan(server_filters=server.build(), predicates=predicates)


def _parse_token(token: str) -> _Clause:
    key, operator, raw_value = _split_token(token)
    spec = search_key(key)
    if spec is None:
        raise typer.BadParameter(f"Unknown search key: {key!r}.")
    if not spec.allows(operator):
        raise typer.BadParameter(
            f"Operator {operator!r} is not allowed for key {key!r}.",
        )
    return _Clause(key=key, spec=spec, operator=operator, raw_value=raw_value)


def _split_token(token: str) -> tuple[str, str, str]:
    found = ((token.find(operator), operator) for operator in _OPERATORS)
    occurrences = [(index, operator) for index, operator in found if index > 0]
    if not occurrences:
        raise typer.BadParameter(
            f"Malformed search token {token!r}; expected key<op>value.",
        )
    # Positional, so a value may contain an operator character without
    # capturing the split -- which declaration-order selection did not.
    index, operator = min(occurrences, key=_leftmost_then_longest)
    value_at = index + len(operator)
    return token[:index], operator, token[value_at:]


def _leftmost_then_longest(occurrence: tuple[int, str]) -> tuple[int, int]:
    """Rank an operator occurrence: earliest first, longest at a tie."""
    index, operator = occurrence
    return index, -len(operator)


def _reject_repeated_keys(clauses: list[_Clause]) -> None:
    seen: dict[str, set[str]] = {}
    for clause in clauses:
        operators = seen.setdefault(clause.key, set())
        if clause.operator in operators or _conflicts_with_range(clause, operators):
            raise typer.BadParameter(
                f"Search key {clause.key!r} appears more than once.",
            )
        operators.add(clause.operator)


def _conflicts_with_range(clause: _Clause, operators: set[str]) -> bool:
    """Allow only a ``>=`` / ``<=`` pair to repeat a range-typed key."""
    range_pair = {_GTE, _LTE}
    if clause.operator in range_pair and operators <= range_pair:
        return False
    return bool(operators)


class _ServerFilterBuilder:
    """Accumulates pushdown clauses into an :class:`OrderListFilters`."""

    def __init__(self) -> None:
        self._number: Optional[str] = None
        self._isin: Optional[str] = None
        self._exchange: Optional[str] = None
        self._direction = OrderDirectionFilter.ALL
        self._states: Optional[list[OrderState]] = None
        self._from: Optional[date] = None
        self._to: Optional[date] = None

    def add(self, clause: _Clause) -> None:
        dispatch = {
            "number": self._set_number,
            "isin": self._set_isin,
            "exchange": self._set_exchange,
            "direction": self._set_direction,
            "status": self._set_status,
            "creation_date_time": self._set_creation_date,
        }[clause.key]
        dispatch(clause)

    def build(self) -> OrderListFilters:
        return OrderListFilters(
            order_direction=self._direction,
            order_states=self._states,
            number=self._number,
            isin=self._isin,
            exchange=self._exchange,
            from_date=self._from,
            to_date=self._to,
        )

    def _set_number(self, clause: _Clause) -> None:
        self._number = clause.raw_value

    def _set_isin(self, clause: _Clause) -> None:
        self._isin = clause.raw_value

    def _set_exchange(self, clause: _Clause) -> None:
        self._exchange = clause.raw_value

    def _set_direction(self, clause: _Clause) -> None:
        direction = _parse_enum(clause, OrderDirection)
        self._direction = OrderDirectionFilter(direction.value)

    def _set_status(self, clause: _Clause) -> None:
        self._states = [_parse_enum(clause, OrderState)]

    def _set_creation_date(self, clause: _Clause) -> None:
        moment = _parse_date(clause)
        if clause.operator in (_GTE, _EQUALITY):
            self._from = moment
        if clause.operator in (_LTE, _EQUALITY):
            self._to = moment


def _build_predicate(clause: _Clause) -> OrderPredicate:
    builders: dict[SearchKeyType, Callable[[_Clause], OrderPredicate]] = {
        SearchKeyType.TEXT: _text_predicate,
        SearchKeyType.NUMERIC: _numeric_predicate,
        SearchKeyType.ENUM: _enum_predicate,
        SearchKeyType.DATE: _date_predicate,
    }
    return builders[clause.spec.key_type](clause)


def _text_predicate(clause: _Clause) -> OrderPredicate:
    field_name = clause.spec.field
    needle = clause.raw_value
    if clause.operator == _SUBSTRING:
        lowered = needle.casefold()
        return lambda order: lowered in str(getattr(order, field_name)).casefold()
    return lambda order: str(getattr(order, field_name)) == needle


def _numeric_predicate(clause: _Clause) -> OrderPredicate:
    field_name = clause.spec.field
    target = _parse_number(clause)
    if clause.operator == _GTE:
        return lambda order: float(getattr(order, field_name)) >= target
    if clause.operator == _LTE:
        return lambda order: float(getattr(order, field_name)) <= target
    return lambda order: float(getattr(order, field_name)) == target


_ENUM_KEY_TYPES: dict[str, type[Enum]] = {
    "status": OrderState,
    "direction": OrderDirection,
    "model": OrderModel,
}


def _enum_predicate(clause: _Clause) -> OrderPredicate:
    field_name = clause.spec.field
    expected = _parse_enum(clause, _ENUM_KEY_TYPES[clause.key])
    return lambda order: getattr(order, field_name) == expected


def _date_predicate(clause: _Clause) -> OrderPredicate:
    field_name = clause.spec.field
    target = _parse_date(clause)
    operator = clause.operator
    return lambda order: _compare_date(
        _order_date(getattr(order, field_name)), operator, target
    )


def _order_date(timestamp: str) -> date:
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).date()


def _compare_date(actual: date, operator: str, target: date) -> bool:
    if operator == _GTE:
        return actual >= target
    if operator == _LTE:
        return actual <= target
    return actual == target


def _parse_number(clause: _Clause) -> float:
    try:
        return float(clause.raw_value)
    except ValueError:
        raise typer.BadParameter(
            f"Value {clause.raw_value!r} for key {clause.key!r} is not numeric.",
        ) from None


def _parse_date(clause: _Clause) -> date:
    try:
        return date.fromisoformat(clause.raw_value)
    except ValueError:
        raise typer.BadParameter(
            f"Value {clause.raw_value!r} for key {clause.key!r}"
            " is not an ISO date (YYYY-MM-DD).",
        ) from None


def _parse_enum(clause: _Clause, enum_type: type[_EnumT]) -> _EnumT:
    by_name = {str(member.value).casefold(): member for member in enum_type}
    member = by_name.get(clause.raw_value.casefold())
    if member is None:
        allowed = ", ".join(sorted(str(choice.value) for choice in enum_type))
        raise typer.BadParameter(
            f"Value {clause.raw_value!r} for key {clause.key!r}"
            f" must be one of: {allowed}.",
        )
    return member
