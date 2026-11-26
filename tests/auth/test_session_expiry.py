"""Session expiry: recorded from the token endpoint, exposed, and warned about."""

import logging
import time
from collections.abc import Iterator
from typing import Optional, cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    SessionInvalidCause,
    SessionInvalidError,
    SmartbrokerClient,
)

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_ACCESS = "access-value"
_REFRESH = "refresh-value"
_SECRET = "secret-value"
_CLIENT_ID = "client-id-value"
_NOW = 1_800_000_000.0
_DAY = 24 * 60 * 60
_THIRTY_DAYS = 30 * _DAY
_WITHIN_THRESHOLD = 6 * _DAY
_PACKAGE_LOGGER = "smartbroker_plus_sdk"


def _token_json(refresh_expires_in: Optional[float] = None) -> dict[str, object]:
    body: dict[str, object] = {
        "access_token": _ACCESS,
        "refresh_token": _REFRESH,
        "expires_in": 180,
        "token_type": "Bearer",
    }
    if refresh_expires_in is not None:
        body["refresh_expires_in"] = refresh_expires_in
    return body


def _token_reply(refresh_expires_in: Optional[float] = None) -> httpx.Response:
    return httpx.Response(200, json=_token_json(refresh_expires_in))


def _rejected_refresh() -> httpx.Response:
    return httpx.Response(
        400,
        json={"error": "invalid_grant", "error_description": "Token is not active"},
    )


def _sync_client(raw: httpx.Client) -> SmartbrokerClient:
    return SmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        client_id=_CLIENT_ID,
        client_secret=_SECRET,
        httpx_client=raw,
    )


def _async_client(raw: httpx.AsyncClient) -> AsyncSmartbrokerClient:
    return AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        client_id=_CLIENT_ID,
        client_secret=_SECRET,
        httpx_client=raw,
    )


def _at(instant: float) -> None:
    when(time).time().thenReturn(instant)


@pytest.fixture()
def near_expiry_log(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[pytest.LogCaptureFixture]:
    """Capture the package's warning records for the whole test."""
    with caplog.at_level(logging.WARNING, logger=_PACKAGE_LOGGER):
        yield caplog


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.levelno == logging.WARNING and record.name.startswith(_PACKAGE_LOGGER)
    ]


class TestSyncSessionExpiry:
    """Sync client: the session expiry follows the token endpoint."""

    def test_an_exchange_records_now_plus_refresh_expires_in(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS))
        client = _sync_client(raw)
        _at(_NOW)

        client.exchange_authorization_code("code", "https://r.co", "verifier")

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    def test_every_refresh_records_the_expiry_it_carries(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_THIRTY_DAYS - _DAY)
        )
        client = _sync_client(raw)
        _at(_NOW)
        client.exchange_authorization_code("code", "https://r.co", "verifier")
        _at(_NOW + _DAY)

        client.refresh_access_token()

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    @pytest.mark.parametrize("refresh_expires_in", [None, 0])
    def test_an_absent_or_zero_refresh_expires_in_is_unknown(
        self, refresh_expires_in: Optional[float]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(refresh_expires_in))
        client = _sync_client(raw)

        client.exchange_authorization_code("code", "https://r.co", "verifier")

        assert client.refresh_expires_at is None

    def test_a_refresh_without_the_field_forgets_the_earlier_expiry(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply()
        )
        client = _sync_client(raw)
        client.exchange_authorization_code("code", "https://r.co", "verifier")

        client.refresh_access_token()

        assert client.refresh_expires_at is None

    def test_reseeding_with_refresh_expires_at_restores_the_expiry(self) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        _at(_NOW)

        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=_NOW + _THIRTY_DAYS
        )

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    def test_reseeding_keeps_an_end_that_has_already_passed(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        _at(_NOW)

        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=_NOW - _DAY
        )

        assert client.refresh_expires_at == _NOW - _DAY

    def test_reseeding_without_refresh_expires_at_leaves_it_unknown(self) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert client.refresh_expires_at is None

    def test_a_fresh_client_does_not_know_its_session_expiry(self) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))

        assert client.refresh_expires_at is None

    def test_logout_forgets_the_session_expiry(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            httpx.Response(204)
        )
        client = _sync_client(raw)
        client.exchange_authorization_code("code", "https://r.co", "verifier")

        client.logout()

        assert client.refresh_expires_at is None

    def test_a_rejected_refresh_names_the_recovery_path(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_rejected_refresh())
        client = _sync_client(raw)
        client.set_credentials(_ACCESS, _REFRESH, expires_in=0)

        with pytest.raises(SessionInvalidError) as caught:
            client.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.REFRESH_JWT_EXPIRED
        assert "invalid_grant: Token is not active" in str(caught.value)
        assert "log out, then log in" in str(caught.value)


class TestSyncNearExpiryWarning:
    """Sync client: one warning record when the session nears its end."""

    def test_a_reseed_within_seven_days_warns_once_with_the_end_date(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        _at(_NOW)

        client.set_credentials(
            _ACCESS,
            _REFRESH,
            expires_in=180,
            refresh_expires_at=_NOW + _WITHIN_THRESHOLD,
        )

        records = _warnings(near_expiry_log)
        assert len(records) == 1
        record = records[0]
        message = record.getMessage()
        assert "2027-01-21" in message
        assert "log out, then log in" in message
        for secret in (_ACCESS, _REFRESH, _SECRET, _CLIENT_ID):
            assert secret not in message

    def test_an_exchange_within_seven_days_warns(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_WITHIN_THRESHOLD))
        client = _sync_client(raw)
        _at(_NOW)

        client.exchange_authorization_code("code", "https://r.co", "verifier")

        assert len(_warnings(near_expiry_log)) == 1

    def test_a_refresh_that_crosses_into_seven_days_warns(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_WITHIN_THRESHOLD)
        )
        client = _sync_client(raw)
        _at(_NOW)
        client.exchange_authorization_code("code", "https://r.co", "verifier")
        assert not _warnings(near_expiry_log)
        _at(_NOW + _THIRTY_DAYS - _WITHIN_THRESHOLD)

        client.refresh_access_token()

        assert len(_warnings(near_expiry_log)) == 1

    def test_a_session_beyond_seven_days_does_not_warn(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        _at(_NOW)

        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=_NOW + 8 * _DAY
        )

        assert not _warnings(near_expiry_log)

    def test_an_unknown_expiry_does_not_warn(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert not _warnings(near_expiry_log)

    def test_the_warning_repeats_at_most_once_per_24_hours(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        end = _NOW + _WITHIN_THRESHOLD
        _at(_NOW)
        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=end
        )
        later = _NOW + _DAY - 1
        _at(later)
        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=end
        )
        assert len(_warnings(near_expiry_log)) == 1
        next_day = _NOW + _DAY
        _at(next_day)

        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=end
        )

        assert len(_warnings(near_expiry_log)) == 2

    def test_the_rate_limit_is_per_client(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        first = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        second = _sync_client(cast(httpx.Client, mock(httpx.Client)))
        _at(_NOW)

        for client in (first, second):
            client.set_credentials(
                _ACCESS,
                _REFRESH,
                expires_in=180,
                refresh_expires_at=_NOW + _WITHIN_THRESHOLD,
            )

        assert len(_warnings(near_expiry_log)) == 2


class TestAsyncSessionExpiry:
    """Async client: the session expiry follows the token endpoint."""

    @pytest.mark.asyncio()
    async def test_an_exchange_records_now_plus_refresh_expires_in(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS))
        client = _async_client(raw)
        _at(_NOW)

        await client.exchange_authorization_code("code", "https://r.co", "verifier")

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    @pytest.mark.asyncio()
    async def test_every_refresh_records_the_expiry_it_carries(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_THIRTY_DAYS - _DAY)
        )
        client = _async_client(raw)
        _at(_NOW)
        await client.exchange_authorization_code("code", "https://r.co", "verifier")
        _at(_NOW + _DAY)

        await client.refresh_access_token()

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    @pytest.mark.asyncio()
    @pytest.mark.parametrize("refresh_expires_in", [None, 0])
    async def test_an_absent_or_zero_refresh_expires_in_is_unknown(
        self, refresh_expires_in: Optional[float]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(refresh_expires_in))
        client = _async_client(raw)

        await client.exchange_authorization_code("code", "https://r.co", "verifier")

        assert client.refresh_expires_at is None

    @pytest.mark.asyncio()
    async def test_reseeding_with_refresh_expires_in_restores_the_expiry(
        self,
    ) -> None:
        client = _async_client(cast(httpx.AsyncClient, mock(httpx.AsyncClient)))
        _at(_NOW)

        client.set_credentials(
            _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=_NOW + _THIRTY_DAYS
        )

        assert client.refresh_expires_at == _NOW + _THIRTY_DAYS

    @pytest.mark.asyncio()
    async def test_reseeding_without_refresh_expires_in_leaves_it_unknown(
        self,
    ) -> None:
        client = _async_client(cast(httpx.AsyncClient, mock(httpx.AsyncClient)))

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert client.refresh_expires_at is None

    @pytest.mark.asyncio()
    async def test_logout_forgets_the_session_expiry(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            httpx.Response(204)
        )
        client = _async_client(raw)
        await client.exchange_authorization_code("code", "https://r.co", "verifier")

        await client.logout()

        assert client.refresh_expires_at is None

    @pytest.mark.asyncio()
    async def test_a_rejected_refresh_names_the_recovery_path(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_rejected_refresh())
        client = _async_client(raw)
        client.set_credentials(_ACCESS, _REFRESH, expires_in=0)

        with pytest.raises(SessionInvalidError) as caught:
            await client.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.REFRESH_JWT_EXPIRED
        assert "log out, then log in" in str(caught.value)


class TestAsyncNearExpiryWarning:
    """Async client: one warning record when the session nears its end."""

    @pytest.mark.asyncio()
    async def test_an_exchange_within_seven_days_warns_once(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(_WITHIN_THRESHOLD))
        client = _async_client(raw)
        _at(_NOW)

        await client.exchange_authorization_code("code", "https://r.co", "verifier")
        await client.refresh_access_token()

        records = _warnings(near_expiry_log)
        assert len(records) == 1
        record = records[0]
        assert "2027-01-21" in record.getMessage()

    @pytest.mark.asyncio()
    async def test_an_unknown_expiry_does_not_warn(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _async_client(cast(httpx.AsyncClient, mock(httpx.AsyncClient)))

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert not _warnings(near_expiry_log)

    @pytest.mark.asyncio()
    async def test_the_warning_repeats_at_most_once_per_24_hours(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _async_client(cast(httpx.AsyncClient, mock(httpx.AsyncClient)))
        _at(_NOW)
        client.set_credentials(
            _ACCESS,
            _REFRESH,
            expires_in=180,
            refresh_expires_at=_NOW + _WITHIN_THRESHOLD,
        )
        _at(_NOW + _DAY - 1)
        client.set_credentials(
            _ACCESS,
            _REFRESH,
            expires_in=180,
            refresh_expires_at=_NOW + _WITHIN_THRESHOLD,
        )
        assert len(_warnings(near_expiry_log)) == 1
        _at(_NOW + _DAY)

        client.set_credentials(
            _ACCESS,
            _REFRESH,
            expires_in=180,
            refresh_expires_at=_NOW + _WITHIN_THRESHOLD,
        )

        assert len(_warnings(near_expiry_log)) == 2
