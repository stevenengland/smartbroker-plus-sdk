"""Tests for transport URL helpers."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import pytest

from smartbroker_plus_api._transport._urls import absolute_url


@pytest.mark.parametrize(
    "base_url,path,expected",
    [
        (
            "https://api.example.com",
            "/token-service/api/v1/token-info",
            "https://api.example.com/token-service/api/v1/token-info",
        ),
        (
            "https://api.example.com/",
            "/token-service/api/v1",
            "https://api.example.com/token-service/api/v1",
        ),
        (
            "https://api.example.com/trading/api/v1",
            "/transaction-service/api/v1/transactions/me",
            "https://api.example.com/transaction-service/api/v1/transactions/me",
        ),
        (
            "https://api.example.com:8443/some/path",
            "/token-service/api/v1/abc",
            "https://api.example.com:8443/token-service/api/v1/abc",
        ),
        (
            "http://localhost:8080",
            "/some/path",
            "http://localhost:8080/some/path",
        ),
    ],
)
def test_absolute_url(base_url: str, path: str, expected: str) -> None:
    assert absolute_url(base_url, path) == expected
