"""Registry-based detail renderers for CLI detail output."""

from typing import Any, Callable

_REGISTRY: dict[type, Callable[[Any], None]] = {}


def register_detail_renderer(model_cls: type, renderer: Callable[[Any], None]) -> None:
    """Register a detail renderer for a model class."""
    _REGISTRY[model_cls] = renderer


def get_detail_renderer(model_cls: type) -> Callable[[Any], None] | None:
    """Look up a registered detail renderer for the given model class."""
    return _REGISTRY.get(model_cls)
