"""The 2FA Python surface announces its removal once the vendor trigger fires.

Every seam here stays silent while the migration switch is on, so the
release that prepares the deprecation ships no new warning at all. Flipping
the switch is what turns each executable 2FA entry point into an announcement
that the seam disappears in 1.0.
"""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import warnings
from typing import Any

import pytest
from mockito import mock

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    AsyncTwoFactorClient,
    AsyncTwoFactorTokenSource,
    SmartbrokerClient,
    TwoFactorClient,
    TwoFactorTokenSource,
)
from smartbroker_plus_sdk import _two_factor_migration as migration

_REMOVAL_RELEASE = "1.0"
_SWITCH = "TWO_FACTOR_ENABLED"

_BASE_URL = "https://api.example.invalid"
_TOKEN_URL = "https://auth.example.invalid/token"


def _disable_two_factor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Select the post-trigger release in which the 2FA step is switched off."""
    monkeypatch.setattr(migration, _SWITCH, False)  # mockito-allow: module attr


def _client(**kwargs: Any) -> SmartbrokerClient:
    return SmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL, **kwargs)


def _captured(action: Any) -> list[warnings.WarningMessage]:
    """Run *action* and return the deprecation warnings it emitted."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        action()
    return [entry for entry in caught if issubclass(entry.category, DeprecationWarning)]


def _assert_announces_removal(caught: list[warnings.WarningMessage]) -> None:
    assert len(caught) == 1
    message = str(caught[0].message)
    assert "deprecated" in message.lower()
    assert _REMOVAL_RELEASE in message


class TestTwoFactorPropertyAccess:
    """Reaching for the client's 2FA resource is an executable entry point."""

    def test_stays_silent_while_the_switch_is_on(self) -> None:
        client = _client()

        assert _captured(lambda: client.two_factor) == []

    def test_announces_removal_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = _client()
        _disable_two_factor(monkeypatch)

        _assert_announces_removal(_captured(lambda: client.two_factor))


class TestInstallingATwoFactorSource:
    """Installing a source is the seam a long-running session reaches for."""

    def test_stays_silent_while_the_switch_is_on(self) -> None:
        client = _client()

        assert _captured(lambda: client.set_two_factor_source(lambda _: "tok")) == []

    def test_announces_removal_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = _client()
        _disable_two_factor(monkeypatch)

        _assert_announces_removal(
            _captured(lambda: client.set_two_factor_source(lambda _: "tok"))
        )


class TestNonDefaultTokenServiceBase:
    """Naming a token-service base is naming a service that goes away."""

    def test_stays_silent_while_the_switch_is_on(self) -> None:
        assert _captured(lambda: _client(token_service_base="/custom/v1")) == []

    def test_announces_removal_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        _assert_announces_removal(
            _captured(lambda: _client(token_service_base="/custom/v1"))
        )

    def test_the_default_base_is_silent_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        assert _captured(_client) == []


def _build_two_factor_client() -> Any:
    return TwoFactorClient(http=mock(), token_service_base="/token-service/api/v1")


def _build_async_two_factor_client() -> Any:
    return AsyncTwoFactorClient(http=mock(), token_service_base="/token-service/api/v1")


def _build_token_source() -> Any:
    return TwoFactorTokenSource(mock(), mock(), "cache-key")


def _build_async_token_source() -> Any:
    return AsyncTwoFactorTokenSource(mock(), mock(), "cache-key")


_EXPORTED_CONSTRUCTORS = (
    _build_two_factor_client,
    _build_async_two_factor_client,
    _build_token_source,
    _build_async_token_source,
)


class TestConstructingAnExported2faType:
    """Building a 2FA client or token source by hand is reaching for the feature."""

    @pytest.mark.parametrize("construct", _EXPORTED_CONSTRUCTORS)
    def test_stays_silent_while_the_switch_is_on(self, construct: Any) -> None:
        assert _captured(construct) == []

    @pytest.mark.parametrize("construct", _EXPORTED_CONSTRUCTORS)
    def test_announces_removal_once_the_switch_is_off(
        self, construct: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        _assert_announces_removal(_captured(construct))


class TestBuildingAnEntryPointClient:
    """The SDK's own client wires a 2FA client up; that is not a 2FA entry point."""

    def test_stays_silent_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        assert _captured(_client) == []

    def test_async_flavour_stays_silent_once_the_switch_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        def build() -> AsyncSmartbrokerClient:
            return AsyncSmartbrokerClient(base_url=_BASE_URL, token_url=_TOKEN_URL)

        assert _captured(build) == []


_EXPORTED_2FA_TYPES = (
    TwoFactorClient,
    AsyncTwoFactorClient,
    TwoFactorTokenSource,
    AsyncTwoFactorTokenSource,
)
_ENTRY_POINT_CLIENTS = (SmartbrokerClient, AsyncSmartbrokerClient)


class TestTheRemovalReleaseIsDocumented:
    """A consumer reading the docs learns the release before the warning fires.

    The warnings are dormant until the vendor trigger, so until then the
    docstrings are the only announcement there is — in both flavours, which
    for the exported 2FA types means the generated twin carries it too.
    """

    @pytest.mark.parametrize("exported", _EXPORTED_2FA_TYPES)
    def test_an_exported_2fa_type_names_it(self, exported: Any) -> None:
        assert _REMOVAL_RELEASE in (exported.__doc__ or "")

    @pytest.mark.parametrize("client_cls", _ENTRY_POINT_CLIENTS)
    def test_the_token_service_base_argument_names_it(self, client_cls: Any) -> None:
        assert _REMOVAL_RELEASE in (client_cls.__doc__ or "")

    @pytest.mark.parametrize("client_cls", _ENTRY_POINT_CLIENTS)
    def test_installing_a_source_names_it(self, client_cls: Any) -> None:
        assert _REMOVAL_RELEASE in (client_cls.set_two_factor_source.__doc__ or "")

    @pytest.mark.parametrize("client_cls", _ENTRY_POINT_CLIENTS)
    def test_the_two_factor_property_names_it(self, client_cls: Any) -> None:
        assert _REMOVAL_RELEASE in (client_cls.two_factor.__doc__ or "")
