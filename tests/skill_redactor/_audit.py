"""Audits the redaction filter tests run against the SDK's models and corpus.

The wire names come from the models the public namespaces export, and the
captured corpus is the observed-reality record the capture pipeline has
already redacted.
"""

from __future__ import annotations

import json
from importlib import import_module
from types import ModuleType
from typing import Any, Iterator, Mapping, get_args, get_origin

from pydantic import BaseModel

from tests.skill_redactor._support import REPO_ROOT, redact_module

_CORPUS = REPO_ROOT / "docs" / "api_official" / "captured_responses"
SENTINEL = "UNREDACTED-VALUE"


_PUBLIC_NAMESPACES = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk.trading",
    "smartbroker_plus_sdk.market",
    "smartbroker_plus_sdk.account",
)


def _is_model(candidate: object) -> bool:
    return isinstance(candidate, type) and issubclass(candidate, BaseModel)


def _models_in(annotation: Any) -> Iterator[type[BaseModel]]:
    """Yield every model an annotation names, however deeply nested."""
    if _is_model(annotation):
        yield annotation
    for argument in get_args(annotation):
        yield from _models_in(argument)


def _exports(namespace: ModuleType) -> list[Any]:
    return [getattr(namespace, name) for name in namespace.__all__]


def _models_declared() -> Iterator[type[BaseModel]]:
    """Yield every Pydantic model a caller can be handed or can hand in.

    The walk starts at what the public namespaces export and follows field
    annotations, so a model reachable only as a nested field is audited too.
    Inherited fields are part of a subclass's own ``model_fields``, so a
    private base class contributes its aliases through its exported children.
    """
    pending = [
        exported
        for namespace in map(import_module, _PUBLIC_NAMESPACES)
        for exported in _exports(namespace)
        if _is_model(exported)
    ]
    seen: set[type[BaseModel]] = set()
    while pending:
        model = pending.pop()
        if model in seen:
            continue
        seen.add(model)
        yield model
        for field in model.model_fields.values():
            pending.extend(_models_in(field.annotation))


def wire_names() -> set[str]:
    """Collect every alias the SDK models can emit through ``by_alias=True``."""
    return {
        field.alias or name
        for model in _models_declared()
        for name, field in model.model_fields.items()
    }


def _is_mapping(annotation: Any) -> bool:
    """Report whether a model annotation contains a mapping anywhere inside it."""
    if get_origin(annotation) in {dict, Mapping}:
        return True
    return any(_is_mapping(arg) for arg in get_args(annotation))


def map_valued_wire_names() -> set[str]:
    """Collect aliases whose value is a map keyed by data rather than wire names."""
    return {
        field.alias or name
        for model in _models_declared()
        for name, field in model.model_fields.items()
        if _is_mapping(field.annotation)
    }


def repopulate(node: Any, sentinel: str) -> Any:
    """Put a recognisable value back wherever the corpus holds a placeholder."""
    if isinstance(node, dict):
        return {key: repopulate(entry, sentinel) for key, entry in node.items()}
    if isinstance(node, list):
        return [repopulate(entry, sentinel) for entry in node]
    if isinstance(node, str) and node.startswith("<") and node.endswith(">"):
        return sentinel
    return node


def corpus() -> list[Any]:
    """Load every document of the captured, already-redacted response corpus."""
    documents = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(_CORPUS.rglob("*.json"))
    ]
    assert documents, f"no corpus documents found under {_CORPUS}"
    return documents


_Trail = tuple[Any, ...]


def _public_children(node: Any, trail: _Trail) -> list[tuple[_Trail, Any]]:
    """Return the members of a node that the field-name rules keep."""
    if isinstance(node, dict):
        return [
            ((*trail, key), entry)
            for key, entry in node.items()
            if key in redact_module.PUBLIC_FIELDS
        ]
    if isinstance(node, list):
        return [((*trail, index), entry) for index, entry in enumerate(node)]
    return []


def public_strings(node: Any, trail: _Trail = ()) -> dict[_Trail, str]:
    """Map each string the field-name rules keep to the path that leads to it."""
    if isinstance(node, str):
        return {trail: node}
    found: dict[_Trail, str] = {}
    for child_trail, child in _public_children(node, trail):
        found.update(public_strings(child, child_trail))
    return found
