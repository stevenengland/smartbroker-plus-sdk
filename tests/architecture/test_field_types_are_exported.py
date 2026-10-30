"""Architecture invariant: a type reachable through an exported model's fields is exported too.

A consumer who reads a field back has to be able to name its type without
importing a private module. Nothing else catches the gap: the re-export tests
pin the names that *are* exported, not the ones that should be. The walk
follows models transitively, so a nested model's own field types are held to
the same rule. Only the package root is checked; which sub-namespace owns a
type is a judgement, not something the field graph can derive.
"""

import enum
import typing

from pydantic import BaseModel

import smartbroker_plus_sdk

_Reachable = dict[type, str]


def _exported_objects() -> list[object]:
    return [
        getattr(smartbroker_plus_sdk, name) for name in smartbroker_plus_sdk.__all__
    ]


def _is_model(candidate: object) -> typing.TypeGuard[type[BaseModel]]:
    return isinstance(candidate, type) and issubclass(candidate, BaseModel)


def _is_field_type(candidate: object) -> typing.TypeGuard[type]:
    return _is_model(candidate) or (
        isinstance(candidate, type) and issubclass(candidate, enum.Enum)
    )


def _types_in(annotation: object) -> typing.Iterator[type]:
    if _is_field_type(annotation):
        yield annotation
    for argument in typing.get_args(annotation):
        yield from _types_in(argument)


def _field_types_of(model: type[BaseModel]) -> typing.Iterator[tuple[type, str]]:
    for field_name, field in model.model_fields.items():
        for field_type in _types_in(field.annotation):
            yield field_type, f"{model.__name__}.{field_name}"


def _reachable_field_types() -> _Reachable:
    """Map every Enum or model reachable through exported models to the first path that reaches it."""
    reachable: _Reachable = {}
    pending = [exported for exported in _exported_objects() if _is_model(exported)]
    visited: set[type] = set()
    while pending:
        model = pending.pop()
        if model in visited:
            continue
        visited.add(model)
        for field_type, path in _field_types_of(model):
            reachable.setdefault(field_type, path)
            if _is_model(field_type):
                pending.append(field_type)
    return reachable


def test_every_field_type_of_an_exported_model_is_exported() -> None:
    exported = {id(obj) for obj in _exported_objects()}
    unexported = sorted(
        f"{field_type.__name__} (via {path})"
        for field_type, path in _reachable_field_types().items()
        if id(field_type) not in exported
    )
    assert not unexported, (
        "Types reachable through exported models but not exported from "
        "smartbroker_plus_sdk:\n" + "\n".join(unexported)
    )
