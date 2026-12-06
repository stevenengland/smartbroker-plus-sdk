"""Session expiry: recorded from the token endpoint, exposed, and warned about."""

import itertools
import logging
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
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
_HOUR = 60 * 60
_DAY = 24 * _HOUR
_THIRTY_DAYS = 30 * _DAY
_WITHIN_THRESHOLD = 6 * _DAY
_PACKAGE_LOGGER = "smartbroker_plus_sdk"
_SESSION_EXPIRY_LOGGER = "smartbroker_plus_sdk._auth._session_expiry"

# One hour past midnight UTC, far from any instant another test module
# freezes, so a session ending a few hours after an end at the same time of
# day still falls on the same date.
_ORIGINS = itertools.count(2_000_000_000 // _DAY * _DAY + _HOUR, _THIRTY_DAYS)

Notice = tuple[str, int, str]
Elapse = Callable[[float], None]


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


def _idle_sync_client() -> SmartbrokerClient:
    return _sync_client(cast(httpx.Client, mock(httpx.Client)))


def _idle_async_client() -> AsyncSmartbrokerClient:
    return _async_client(cast(httpx.AsyncClient, mock(httpx.AsyncClient)))


def _reseed(
    client: SmartbrokerClient | AsyncSmartbrokerClient, refresh_expires_at: float
) -> None:
    client.set_credentials(
        _ACCESS, _REFRESH, expires_in=180, refresh_expires_at=refresh_expires_at
    )


def _exchanged_sync_client(refresh_expires_in: float) -> SmartbrokerClient:
    raw = cast(httpx.Client, mock(httpx.Client))
    when(raw).post(...).thenReturn(_token_reply(refresh_expires_in))
    client = _sync_client(raw)
    client.exchange_authorization_code("code", "https://r.co", "verifier")
    return client


async def _exchanged_async_client(
    refresh_expires_in: float,
) -> AsyncSmartbrokerClient:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw).post(...).thenReturn(_token_reply(refresh_expires_in))
    client = _async_client(raw)
    await client.exchange_authorization_code("code", "https://r.co", "verifier")
    return client


def _at(instant: float) -> None:
    when(time).time().thenReturn(instant)


@pytest.fixture(autouse=True)
def origin() -> float:
    """Freeze the wall clock at an instant no earlier test has used.

    The near-end warning is limited per process and nothing resets that
    limit, so every test needs end dates of its own. Each origin lies 30 days
    after the previous one, which keeps every end a test derives from it,
    within the 7-day window, apart from every other test's.
    """
    instant = float(next(_ORIGINS))
    _at(instant)
    return instant


@pytest.fixture()
def elapse() -> Elapse:
    """Stand in for the elapsed clock, starting at the current reading.

    ``elapse(seconds)`` makes ``time.monotonic`` report that many seconds
    since the test began; readings must only grow within the test.
    """
    start = time.monotonic()

    def _to(seconds: float) -> None:
        when(time).monotonic().thenReturn(start + seconds)

    _to(0)
    return _to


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


def _notices(caplog: pytest.LogCaptureFixture) -> list[Notice]:
    return [
        (record.name, record.levelno, record.getMessage())
        for record in caplog.records
        if record.name.startswith(_PACKAGE_LOGGER)
    ]


def _notice(end: float) -> Notice:
    end_date = datetime.fromtimestamp(end, tz=timezone.utc).date().isoformat()
    return (
        _SESSION_EXPIRY_LOGGER,
        logging.WARNING,
        f"the session ends on {end_date} (UTC); "
        "log out, then log in to start a new session",
    )


class TestSyncSessionExpiry:
    """Sync client: the session expiry follows the token endpoint."""

    def test_an_exchange_records_now_plus_refresh_expires_in(
        self, origin: float
    ) -> None:
        client = _exchanged_sync_client(_THIRTY_DAYS)

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

    def test_every_refresh_records_the_expiry_it_carries(self, origin: float) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_THIRTY_DAYS - _DAY)
        )
        client = _sync_client(raw)
        client.exchange_authorization_code("code", "https://r.co", "verifier")
        _at(origin + _DAY)

        client.refresh_access_token()

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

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

    def test_reseeding_with_refresh_expires_at_restores_the_expiry(
        self, origin: float
    ) -> None:
        client = _idle_sync_client()

        _reseed(client, origin + _THIRTY_DAYS)

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

    def test_reseeding_keeps_an_end_that_has_already_passed(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _idle_sync_client()

        _reseed(client, origin - _DAY)

        assert client.refresh_expires_at == origin - _DAY

    def test_reseeding_without_refresh_expires_at_leaves_it_unknown(self) -> None:
        client = _idle_sync_client()

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert client.refresh_expires_at is None

    def test_a_fresh_client_does_not_know_its_session_expiry(self) -> None:
        client = _idle_sync_client()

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
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        end = origin + _WITHIN_THRESHOLD

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end)]
        message = near_expiry_log.records[0].getMessage()
        for secret in (_ACCESS, _REFRESH, _SECRET, _CLIENT_ID):
            assert secret not in message

    def test_an_exchange_within_seven_days_warns(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        _exchanged_sync_client(_WITHIN_THRESHOLD)

        assert len(_warnings(near_expiry_log)) == 1

    def test_a_refresh_that_crosses_into_seven_days_warns(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_WITHIN_THRESHOLD)
        )
        client = _sync_client(raw)
        client.exchange_authorization_code("code", "https://r.co", "verifier")
        assert not _warnings(near_expiry_log)
        _at(origin + _THIRTY_DAYS - _WITHIN_THRESHOLD)

        client.refresh_access_token()

        assert len(_warnings(near_expiry_log)) == 1

    def test_a_session_beyond_seven_days_does_not_warn(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        _reseed(_idle_sync_client(), origin + 8 * _DAY)

        assert not _warnings(near_expiry_log)

    def test_an_unknown_expiry_does_not_warn(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _idle_sync_client()

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert not _warnings(near_expiry_log)

    def test_the_warning_repeats_once_24_hours_have_elapsed(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        client = _idle_sync_client()
        end = origin + _WITHIN_THRESHOLD
        _reseed(client, end)
        elapse(_DAY - 1)
        _reseed(client, end)
        assert len(_warnings(near_expiry_log)) == 1
        elapse(_DAY)

        _reseed(client, end)

        assert len(_warnings(near_expiry_log)) == 2


class TestNearExpiryWarningAcrossClients:
    """Every client in the process shares one limit per rendered end."""

    def test_a_reseeded_client_does_not_repeat_what_an_exchange_logged(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        exchanged = _exchanged_sync_client(_WITHIN_THRESHOLD)
        end = cast(float, exchanged.refresh_expires_at)

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end)]

    def test_two_exchanging_sync_clients_with_one_end_warn_once(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        for _ in range(2):
            _exchanged_sync_client(_WITHIN_THRESHOLD)

        assert _notices(near_expiry_log) == [_notice(origin + _WITHIN_THRESHOLD)]

    @pytest.mark.asyncio()
    async def test_two_async_clients_with_one_end_warn_once(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        await _exchanged_async_client(_WITHIN_THRESHOLD)

        _reseed(_idle_async_client(), end)

        assert _notices(near_expiry_log) == [_notice(end)]

    @pytest.mark.asyncio()
    async def test_a_sync_and_an_async_client_with_one_end_warn_once(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        _reseed(_idle_sync_client(), end)

        await _exchanged_async_client(_WITHIN_THRESHOLD)

        assert _notices(near_expiry_log) == [_notice(end)]

    def test_ends_that_render_as_one_date_share_the_warning(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        stored_end = origin + _WITHIN_THRESHOLD
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply(_WITHIN_THRESHOLD))
        reader = _sync_client(raw)
        _reseed(reader, stored_end)
        _at(origin + 0.25)
        reader.refresh_access_token()

        _exchanged_sync_client(_WITHIN_THRESHOLD + 3 * _HOUR)

        assert reader.refresh_expires_at == stored_end + 0.25
        assert _notices(near_expiry_log) == [_notice(stored_end)]

    def test_each_end_date_is_remembered_on_its_own(
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        first = origin + _WITHIN_THRESHOLD
        second = first - _DAY

        for end in (first, second, first):
            _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(first), _notice(second)]

    def test_any_client_repeats_the_warning_once_24_hours_have_elapsed(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        _reseed(_idle_sync_client(), end)
        elapse(_DAY - 1)
        _reseed(_idle_sync_client(), end)
        assert _notices(near_expiry_log) == [_notice(end)]
        elapse(_DAY)

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end), _notice(end)]

    def test_an_ended_session_repeats_once_24_hours_have_elapsed(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        end = origin - _HOUR
        _reseed(_idle_sync_client(), end)
        elapse(_DAY - 1)
        _reseed(_idle_sync_client(), end)
        assert _notices(near_expiry_log) == [_notice(end)]
        elapse(_DAY)

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end), _notice(end)]

    def test_moving_the_wall_clock_forward_does_not_repeat_the_warning(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        _reseed(_idle_sync_client(), end)
        elapse(_HOUR)
        _at(origin + 2 * _DAY)

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end)]

    def test_moving_the_wall_clock_back_does_not_silence_the_repeat(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        _reseed(_idle_sync_client(), end)
        _at(origin - _HOUR)
        elapse(_DAY)

        _reseed(_idle_sync_client(), end)

        assert _notices(near_expiry_log) == [_notice(end), _notice(end)]


class TestAsyncSessionExpiry:
    """Async client: the session expiry follows the token endpoint."""

    @pytest.mark.asyncio()
    async def test_an_exchange_records_now_plus_refresh_expires_in(
        self, origin: float
    ) -> None:
        client = await _exchanged_async_client(_THIRTY_DAYS)

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

    @pytest.mark.asyncio()
    async def test_every_refresh_records_the_expiry_it_carries(
        self, origin: float
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply(_THIRTY_DAYS)).thenReturn(
            _token_reply(_THIRTY_DAYS - _DAY)
        )
        client = _async_client(raw)
        await client.exchange_authorization_code("code", "https://r.co", "verifier")
        _at(origin + _DAY)

        await client.refresh_access_token()

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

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
        self, origin: float
    ) -> None:
        client = _idle_async_client()

        _reseed(client, origin + _THIRTY_DAYS)

        assert client.refresh_expires_at == origin + _THIRTY_DAYS

    @pytest.mark.asyncio()
    async def test_reseeding_without_refresh_expires_in_leaves_it_unknown(
        self,
    ) -> None:
        client = _idle_async_client()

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
        self, origin: float, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = await _exchanged_async_client(_WITHIN_THRESHOLD)

        await client.refresh_access_token()

        assert _notices(near_expiry_log) == [_notice(origin + _WITHIN_THRESHOLD)]

    @pytest.mark.asyncio()
    async def test_an_unknown_expiry_does_not_warn(
        self, near_expiry_log: pytest.LogCaptureFixture
    ) -> None:
        client = _idle_async_client()

        client.set_credentials(_ACCESS, _REFRESH, expires_in=180)

        assert not _warnings(near_expiry_log)

    @pytest.mark.asyncio()
    async def test_the_warning_repeats_once_24_hours_have_elapsed(
        self,
        origin: float,
        elapse: Elapse,
        near_expiry_log: pytest.LogCaptureFixture,
    ) -> None:
        end = origin + _WITHIN_THRESHOLD
        _reseed(_idle_async_client(), end)
        elapse(_DAY - 1)
        _reseed(_idle_async_client(), end)
        assert len(_warnings(near_expiry_log)) == 1
        elapse(_DAY)

        _reseed(_idle_async_client(), end)

        assert len(_warnings(near_expiry_log)) == 2
