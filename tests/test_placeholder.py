"""Placeholder test — proves the toolchain works end-to-end."""

from smartbroker_plus_sdk import __main__


def test_package_is_importable() -> None:
    assert __main__ is not None
