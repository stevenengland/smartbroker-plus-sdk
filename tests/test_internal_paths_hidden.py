"""Canary tests: old un-prefixed internal paths must not be importable."""

import importlib

import pytest

_HIDDEN_PATHS = [
    "smartbroker_plus_api.auth.oauth",
    "smartbroker_plus_api.models.common",
    "smartbroker_plus_api.resources.orders_v2",
    "smartbroker_plus_api.transport.http_client",
    "smartbroker_plus_api.client",
]


@pytest.mark.parametrize("module_path", _HIDDEN_PATHS)
def test_internal_module_not_importable(module_path: str) -> None:
    with pytest.raises(ImportError):
        importlib.import_module(module_path)
