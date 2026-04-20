"""Tests for the CLI detail renderers registry."""

from smartbroker_plus_api._cli._detail_renderers import (
    get_detail_renderer,
    register_detail_renderer,
)


def test_register_and_get() -> None:
    called: list[object] = []

    def renderer(obj: object) -> None:
        called.append(obj)

    register_detail_renderer(type("_DummyModel", (), {}), renderer)
    retrieved = get_detail_renderer(type("_DummyModel", (), {}))
    # Separate registrations produce different anonymous types
    assert retrieved is None


def test_register_and_retrieve_same_cls() -> None:
    called: list[object] = []
    sentinel_cls = type("_Sentinel", (), {})

    def renderer(obj: object) -> None:
        called.append(obj)

    register_detail_renderer(sentinel_cls, renderer)
    retrieved = get_detail_renderer(sentinel_cls)
    assert retrieved is renderer


def test_get_unregistered_returns_none() -> None:
    unregistered_cls = type("_Other", (), {})
    assert get_detail_renderer(unregistered_cls) is None
