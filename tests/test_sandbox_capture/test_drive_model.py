"""Behaviour tests for ``capture_responses._drive_model`` + entry point.

Covers PRD #320 / slice #323:

- ``__main__`` exit codes 0 / 1 / 2.
- Bounded retry on ``StopLimitTooLowError`` / ``InvalidLimitStepError``.
- Failure collection on ``CaptureSession.failures``.
- ``ERROR``-level log lines carrying the vendor ``messageKey``.
- Run-continues semantics across the descriptor manifest.
"""

from __future__ import annotations

import logging
import time
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import pytest
from mockito import ANY, mock, unstub, verify, when

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import ProblemDetail
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    StopLimitTooLowError,
)
from tests.sandbox import capture_responses
from tests.sandbox._capture_manifest import (  # private-import-allow: test-suite-internal helper
    run_stamped_descriptors,
)
from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    BelowSpot,
)
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    CleanupRegistry,
)
from tests.sandbox.mutating._descriptors import (  # private-import-allow: test-suite-internal helper
    LimitDescriptor,
    MarketDescriptor,
)


def _problem(message_key: str) -> ProblemDetail:
    return ProblemDetail(status=400, properties={"messageKey": message_key})


def _stop_limit_low() -> StopLimitTooLowError:
    return StopLimitTooLowError(
        "stop-limit too low", problem_detail=_problem("STOPLIMIT_LOW")
    )


def _false_limit_step() -> InvalidLimitStepError:
    return InvalidLimitStepError(
        "invalid step", problem_detail=_problem("FALSELIMITSTEP")
    )


def _client_stub() -> SimpleNamespace:
    return SimpleNamespace(orders=mock(), order_modifications=mock())


def _market_descriptor(name: str = "market_buy_equity") -> MarketDescriptor:
    return MarketDescriptor(
        name=name,
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
    )


def _limit_descriptor(name: str = "limit_buy_basic") -> LimitDescriptor:
    return LimitDescriptor(
        name=name,
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.20")),
    )


def _stub_spot_resolver(session: capture_responses.CaptureSession) -> None:
    """Stub ``resolve_spot`` to memoise a flat 100 spot into the session cache."""
    when(capture_responses).resolve_spot(
        ANY,
        isin=MERCEDES_BENZ_GETTEX.isin,
        exchange=MERCEDES_BENZ_GETTEX.exchange,
        units=Decimal("1"),
        portfolio_id="P-MUT",
        cache=session.spot_cache,
    ).thenAnswer(
        lambda *a, **kw: kw["cache"].setdefault(
            (kw["isin"], kw["exchange"]),
            Decimal("100"),
        ),
    )


def _settled_order(status: str = "EXECUTED") -> SimpleNamespace:
    """An ``orders.get`` result whose single item carries ``status``."""
    return SimpleNamespace(items=[SimpleNamespace(status=status)])


class TestDescriptorFailureModel:
    """Structural contract on the failure record."""

    def test_descriptor_failure_is_frozen_dataclass_with_required_fields(self) -> None:
        from dataclasses import fields, is_dataclass

        failure_cls = capture_responses.DescriptorFailure
        assert is_dataclass(failure_cls)
        field_names = {field.name for field in fields(failure_cls)}
        assert field_names == {
            "descriptor",
            "stage",
            "message_key",
            "detail",
            "resolved_spot",
            "submitted_price",
        }

        with pytest.raises(Exception):
            failure = failure_cls(
                descriptor="d",
                stage="resolve",
                message_key=None,
                detail="oops",
            )
            failure.detail = "mutated"  # type: ignore[misc]

    def test_capture_session_starts_with_empty_failures_list(self) -> None:
        session = capture_responses.CaptureSession()
        assert session.failures == []


class TestEntryPointExitCodes:
    """``python -m tests.sandbox.capture_responses`` exit codes."""

    def teardown_method(self) -> None:
        unstub()

    def _good_env(self) -> dict[str, str]:
        return {
            "SB_SANDBOX_BASE_URL": "https://api.sand.example.com",
            "SB_SANDBOX_CLIENT_ID": "cid",
            "SB_SANDBOX_CLIENT_SECRET": "secret",
            "SB_SANDBOX_MUTATING_PORTFOLIO_ID": "P-MUT",
        }

    def test_exits_0_when_all_descriptors_succeed(self) -> None:
        env = self._good_env()
        when(capture_responses)._capture_all(env).thenReturn(0)

        assert capture_responses._run_from_env(env=env) == 0

    def test_exits_1_when_any_descriptor_fails(self) -> None:
        env = self._good_env()

        def _fake_capture(_env: dict[str, str]) -> int:
            return 1

        when(capture_responses)._capture_all(env).thenAnswer(_fake_capture)

        assert capture_responses._run_from_env(env=env) == 1

    def test_exits_2_on_missing_env_var(self) -> None:
        env = {"SB_SANDBOX_BASE_URL": "https://api.sand.example.com"}
        with pytest.raises(SystemExit) as exc_info:
            capture_responses._run_from_env(env=env)
        assert exc_info.value.code == 2

    def test_exits_2_when_base_url_lacks_sand(self) -> None:
        env = {
            "SB_SANDBOX_BASE_URL": "https://api.example.com",
            "SB_SANDBOX_CLIENT_ID": "cid",
            "SB_SANDBOX_CLIENT_SECRET": "secret",
            "SB_SANDBOX_MUTATING_PORTFOLIO_ID": "P-MUT",
        }
        with pytest.raises(SystemExit) as exc_info:
            capture_responses._run_from_env(env=env)
        assert exc_info.value.code == 2


class TestDriveModelRetry:
    """Bounded retry on STOPLIMIT_LOW / FALSELIMITSTEP after resolve."""

    def teardown_method(self) -> None:
        unstub()

    def test_retries_once_on_stop_limit_too_low_then_succeeds(self) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        when(capture_responses).resolve_spot(
            ANY,
            isin=MERCEDES_BENZ_GETTEX.isin,
            exchange=MERCEDES_BENZ_GETTEX.exchange,
            units=Decimal("1"),
            portfolio_id="P-MUT",
            cache=session.spot_cache,
        ).thenAnswer(
            lambda *a, **kw: kw["cache"].setdefault(
                (kw["isin"], kw["exchange"]),
                Decimal("100"),
            ),
        )

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenRaise(_stop_limit_low()).thenReturn(
            calculated,
        )
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.order_modifications).get_modification_properties(...).thenReturn(
            mock(),
        )

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "limit",
            registry,
            session,
        )

        verify(client.orders, times=2).calculate(...)
        verify(client.orders, times=1).place(...)
        assert session.failures == []

    def test_retries_once_on_invalid_limit_step_then_succeeds(self) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        when(capture_responses).resolve_spot(
            ANY,
            isin=MERCEDES_BENZ_GETTEX.isin,
            exchange=MERCEDES_BENZ_GETTEX.exchange,
            units=Decimal("1"),
            portfolio_id="P-MUT",
            cache=session.spot_cache,
        ).thenAnswer(
            lambda *a, **kw: kw["cache"].setdefault(
                (kw["isin"], kw["exchange"]),
                Decimal("100"),
            ),
        )

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenRaise(_false_limit_step()).thenReturn(
            calculated,
        )
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.order_modifications).get_modification_properties(...).thenReturn(
            mock(),
        )

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "limit",
            registry,
            session,
        )

        verify(client.orders, times=2).calculate(...)
        assert session.failures == []

    def test_evicts_cache_entry_before_retry(self) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        observed_cache_misses: list[bool] = []

        def _resolve(*_args: object, **kwargs: object) -> Decimal:
            cache = cast(dict[tuple[str, str], Decimal], kwargs["cache"])
            key = (cast(str, kwargs["isin"]), cast(str, kwargs["exchange"]))
            observed_cache_misses.append(key not in cache)
            cache[key] = Decimal("100")
            return Decimal("100")

        when(capture_responses).resolve_spot(
            ANY,
            isin=MERCEDES_BENZ_GETTEX.isin,
            exchange=MERCEDES_BENZ_GETTEX.exchange,
            units=Decimal("1"),
            portfolio_id="P-MUT",
            cache=session.spot_cache,
        ).thenAnswer(_resolve)

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenRaise(_stop_limit_low()).thenReturn(
            calculated,
        )
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.order_modifications).get_modification_properties(...).thenReturn(
            mock(),
        )

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "limit",
            registry,
            session,
        )

        assert observed_cache_misses == [True, True]

    @pytest.mark.allow_logs
    def test_second_consecutive_rejection_aborts_descriptor_and_records_failure(
        self,
    ) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor(name="limit_buy_basic")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        when(capture_responses).resolve_spot(
            ANY,
            isin=MERCEDES_BENZ_GETTEX.isin,
            exchange=MERCEDES_BENZ_GETTEX.exchange,
            units=Decimal("1"),
            portfolio_id="P-MUT",
            cache=session.spot_cache,
        ).thenAnswer(
            lambda *a, **kw: kw["cache"].setdefault(
                (kw["isin"], kw["exchange"]),
                Decimal("100"),
            ),
        )

        when(client.orders).calculate(...).thenRaise(_stop_limit_low()).thenRaise(
            _stop_limit_low(),
        )

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "limit",
            registry,
            session,
        )

        verify(client.orders, times=2).calculate(...)
        verify(client.orders, times=0).place(...)
        assert len(session.failures) == 1
        failure = session.failures[0]
        assert failure.descriptor == "limit_buy_basic"
        assert failure.stage == "calculate"
        assert failure.message_key == "STOPLIMIT_LOW"
        assert failure.resolved_spot == Decimal("100")
        assert failure.submitted_price == Decimal("80")


class TestFailureLogging:
    """Per-failure log line at ERROR level, carrying message_key."""

    def teardown_method(self) -> None:
        unstub()

    def test_logs_at_error_level_with_message_key(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = _client_stub()
        descriptor = _market_descriptor(name="market_buy_equity")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        when(client.orders).calculate(...).thenRaise(
            StopLimitTooLowError(
                "stop-limit too low",
                problem_detail=_problem("STOPLIMIT_LOW"),
            ),
        ).thenRaise(
            StopLimitTooLowError(
                "stop-limit too low",
                problem_detail=_problem("STOPLIMIT_LOW"),
            ),
        )

        with caplog.at_level(logging.ERROR, logger="sandbox.capture"):
            capture_responses._drive_model(
                cast(SmartbrokerClient, client),
                "P-MUT",
                descriptor,
                "market",
                registry,
                session,
            )

        error_records = [
            record for record in caplog.records if record.levelno == logging.ERROR
        ]
        assert error_records, "expected at least one ERROR log line"
        joined = " ".join(record.getMessage() for record in error_records)
        assert "STOPLIMIT_LOW" in joined
        assert "market_buy_equity" in joined
        assert "calculate" in joined

    def test_log_line_carries_resolved_spot_and_submitted_price(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor(name="limit_buy_basic")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        when(capture_responses).resolve_spot(
            ANY,
            isin=MERCEDES_BENZ_GETTEX.isin,
            exchange=MERCEDES_BENZ_GETTEX.exchange,
            units=Decimal("1"),
            portfolio_id="P-MUT",
            cache=session.spot_cache,
        ).thenAnswer(
            lambda *a, **kw: kw["cache"].setdefault(
                (kw["isin"], kw["exchange"]),
                Decimal("100"),
            ),
        )
        when(client.orders).calculate(...).thenRaise(_stop_limit_low()).thenRaise(
            _stop_limit_low(),
        )

        with caplog.at_level(logging.ERROR, logger="sandbox.capture"):
            capture_responses._drive_model(
                cast(SmartbrokerClient, client),
                "P-MUT",
                descriptor,
                "limit",
                registry,
                session,
            )

        joined = " ".join(
            record.getMessage()
            for record in caplog.records
            if record.levelno == logging.ERROR
        )
        assert "spot=100" in joined
        assert "price=80" in joined


class TestModifyStageFailure:
    """Modification-properties failures on resting models must surface."""

    def teardown_method(self) -> None:
        unstub()

    @pytest.mark.allow_logs
    def test_records_modify_failure_when_mod_props_raises(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor(name="limit_buy_basic")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()
        _stub_spot_resolver(session)

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenReturn(calculated)
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.order_modifications).get_modification_properties(...).thenRaise(
            _stop_limit_low(),
        )

        with caplog.at_level(logging.ERROR, logger="sandbox.capture"):
            capture_responses._drive_model(
                cast(SmartbrokerClient, client),
                "P-MUT",
                descriptor,
                "limit",
                registry,
                session,
            )

        assert len(session.failures) == 1
        failure = session.failures[0]
        assert failure.descriptor == "limit_buy_basic"
        assert failure.stage == "modify"
        assert failure.message_key == "STOPLIMIT_LOW"
        joined = " ".join(
            record.getMessage()
            for record in caplog.records
            if record.levelno == logging.ERROR
        )
        assert "limit_buy_basic" in joined
        assert "modify" in joined


class TestFillingModelSettlement:
    """Filling models (MARKET, QUOTE) poll to a terminal state, no cancel."""

    def teardown_method(self) -> None:
        unstub()

    def test_polls_to_terminal_then_skips_mod_props_and_cancel(self) -> None:
        client = _client_stub()
        descriptor = _market_descriptor(name="market_buy_equity")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenReturn(calculated)
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.orders).get("P-MUT", "n-1").thenReturn(_settled_order("EXECUTED"))

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "market",
            registry,
            session,
        )

        verify(client.orders, times=1).get("P-MUT", "n-1")
        verify(client.order_modifications, times=0).get_modification_properties(...)
        verify(client.orders, times=0).cancel(...)
        assert session.failures == []

    @pytest.mark.allow_logs
    def test_records_settle_failure_when_order_never_terminal(self) -> None:
        client = _client_stub()
        descriptor = _market_descriptor(name="market_buy_equity")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenReturn(calculated)
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="o-1", number="n-1")
        )
        when(client.orders).get("P-MUT", "n-1").thenReturn(_settled_order("OPEN"))
        when(time).sleep(...).thenReturn(None)

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "market",
            registry,
            session,
        )

        assert len(session.failures) == 1
        failure = session.failures[0]
        assert failure.descriptor == "market_buy_equity"
        assert failure.stage == "settle"


class TestDriveModelIdentifierRouting:
    """``_drive_model`` addresses each endpoint with the identifier it needs."""

    def teardown_method(self) -> None:
        unstub()

    def test_inspects_by_order_id_and_cancels_by_order_number(self) -> None:
        client = _client_stub()
        descriptor = _limit_descriptor(name="limit_buy_basic")
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()
        _stub_spot_resolver(session)

        calculated = SimpleNamespace(order_data=mock())
        when(client.orders).calculate(...).thenReturn(calculated)
        # id 7875347 ≠ number 7881447 — only the number cancels (issue #362).
        when(client.orders).place(...).thenReturn(
            SimpleNamespace(id="7875347", number="7881447")
        )
        when(client.order_modifications).get_modification_properties(...).thenReturn(
            mock(),
        )

        capture_responses._drive_model(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptor,
            "limit",
            registry,
            session,
        )

        verify(client.order_modifications).get_modification_properties(
            portfolio_id="P-MUT", order_id="7875347"
        )
        verify(client.orders).cancel("P-MUT", "7881447")
        assert session.failures == []


class TestRunContinuesAfterFailure:
    """One descriptor failing must not abort subsequent descriptors."""

    def teardown_method(self) -> None:
        unstub()

    def test_drive_descriptors_attempts_every_entry_when_first_fails(self) -> None:
        client = _client_stub()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        attempted: list[str] = []

        def _fake_drive_model(
            _client: object,
            _portfolio_id: str,
            descriptor: object,
            model: str,
            _registry: object,
            sess: capture_responses.CaptureSession,
        ) -> None:
            attempted.append(model)
            if model == "first":
                sess.failures.append(
                    capture_responses.DescriptorFailure(
                        descriptor=cast(MarketDescriptor, descriptor).name,
                        stage="calculate",
                        message_key="STOPLIMIT_LOW",
                        detail="oops",
                    ),
                )

        when(capture_responses)._drive_model(...).thenAnswer(_fake_drive_model)

        descriptors = [
            ("first", "buy", _market_descriptor(name="d1")),
            ("second", "buy", _market_descriptor(name="d2")),
            ("third", "buy", _market_descriptor(name="d3")),
        ]
        capture_responses._drive_descriptors(
            cast(SmartbrokerClient, client),
            "P-MUT",
            descriptors,
            registry,
            session,
        )

        assert attempted == ["first", "second", "third"]
        assert len(session.failures) == 1


class TestRestingSellManifest:
    """The capture manifest now carries the five resting-SELL descriptors."""

    def test_capture_descriptors_includes_five_resting_sell_basics(self) -> None:
        names = {
            descriptor.name
            for _model, _direction, descriptor in capture_responses._CAPTURE_DESCRIPTORS
        }
        assert {
            "limit_sell_basic",
            "stop_loss_sell_basic",
            "stop_limit_sell_basic",
            "oco_sell_basic",
            "trailing_stop_loss_sell_basic",
        }.issubset(names)

    def test_each_resting_sell_descriptor_is_direction_sell_one_unit_gettex(
        self,
    ) -> None:
        resting_names = {
            "limit_sell_basic",
            "stop_loss_sell_basic",
            "stop_limit_sell_basic",
            "oco_sell_basic",
            "trailing_stop_loss_sell_basic",
        }
        seen: set[str] = set()
        for model, direction, descriptor in capture_responses._CAPTURE_DESCRIPTORS:
            if descriptor.name not in resting_names:
                continue
            seen.add(descriptor.name)
            assert direction == "sell"
            assert cast(MarketDescriptor, descriptor).direction == "SELL"
            assert cast(MarketDescriptor, descriptor).units == pytest.approx(1.0)
            assert cast(MarketDescriptor, descriptor).asset is MERCEDES_BENZ_GETTEX
            assert (
                cast(MarketDescriptor, descriptor).validity_type == "GOOD_FOR_THE_DAY"
            )
            assert model in {
                "limit",
                "stop_loss",
                "stop_limit",
                "oco",
                "trailing_stop_loss",
            }
        assert seen == resting_names


_NO_PRICE = object()


def _carries_a_price(descriptor: object) -> bool:
    return getattr(descriptor, "price_nudge_ticks", _NO_PRICE) is not _NO_PRICE


def _committed_priceless() -> list[Any]:
    """The manifest's own price-less descriptors, unstamped."""
    return [
        descriptor
        for _model, _direction, descriptor in capture_responses._CAPTURE_DESCRIPTORS
        if not _carries_a_price(descriptor)
    ]


def _discriminator(descriptor: Any) -> object:
    """Return the one field this descriptor's model varies per run.

    A model with a resting price moves it and keeps its declared size;
    one without pays for its uniqueness in size instead.
    """
    if _carries_a_price(descriptor):
        return ("ticks", descriptor.price_nudge_ticks)
    return ("units", descriptor.units)


class TestRunStampedManifest:
    """The operator's payloads vary per run, like the tier's do."""

    def test_two_runs_place_different_priced_payloads(self) -> None:
        first = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-one"})
        second = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-two"})
        for (_m, _d, one), (_m2, _d2, two) in zip(first, second):
            if _carries_a_price(one):
                assert _discriminator(one) != _discriminator(two)

    def test_a_priceless_slot_is_left_exactly_as_declared(self) -> None:
        """MARKET and QUOTE payloads are not varied; their repeats are retried."""
        stamped = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-one"})
        priceless = [e[2] for e in stamped if not _carries_a_price(e[2])]
        assert priceless
        for descriptor, committed in zip(priceless, _committed_priceless()):
            assert descriptor == committed

    def test_a_priced_slot_keeps_the_size_it_declared(self) -> None:
        stamped = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-one"})
        priced = [entry[2] for entry in stamped if _carries_a_price(entry[2])]
        assert priced
        for descriptor in priced:
            assert descriptor.units == pytest.approx(1.0)

    def test_a_pinned_run_id_re_captures_the_same_payloads(self) -> None:
        first = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "pinned"})
        second = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "pinned"})
        assert [entry[2] for entry in first] == [entry[2] for entry in second]

    def test_two_priced_slots_sharing_a_model_do_not_collide(self) -> None:
        stamped = run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-one"})
        marks = [
            _discriminator(descriptor)
            for _m, _d, descriptor in stamped
            if _carries_a_price(descriptor)
        ]
        assert len(set(marks)) == len(marks)

    def test_the_committed_manifest_is_left_unstamped(self) -> None:
        run_stamped_descriptors({"SB_SANDBOX_RUN_ID": "run-one"})
        for _model, _direction, descriptor in capture_responses._CAPTURE_DESCRIPTORS:
            assert descriptor.units == pytest.approx(1.0)


class TestDispatchRoutesRestingSellToBracket:
    """``_drive_descriptors`` routes resting-SELL entries through the bracket."""

    def teardown_method(self) -> None:
        unstub()

    def test_resting_sell_descriptor_invokes_bracket_helper(self) -> None:
        client = _client_stub()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        descriptor = next(
            entry[2]
            for entry in capture_responses._CAPTURE_DESCRIPTORS
            if entry[2].name == "limit_sell_basic"
        )

        captured: list[str] = []

        def _fake_bracket(*_args: object, **kwargs: object) -> None:
            seen = kwargs.get("descriptor", _args[2])
            captured.append(cast(LimitDescriptor, seen).name)

        when(capture_responses).bracket_resting_sell(
            ANY, ANY, ANY, ANY, spot_resolver=ANY, account_lookup=ANY
        ).thenAnswer(_fake_bracket)
        # Stub _drive_model to assert it is NOT invoked for the resting SELL.
        drive_calls: list[str] = []

        def _record_drive(*args: object, **_kw: object) -> None:
            drive_calls.append(cast(str, args[3]))

        when(capture_responses)._drive_model(...).thenAnswer(_record_drive)

        capture_responses._drive_descriptors(
            cast(SmartbrokerClient, client),
            "P-MUT",
            [("limit", "sell", descriptor)],
            registry,
            session,
        )

        assert captured == ["limit_sell_basic"]
        assert drive_calls == []
        assert session.failures == []

    def test_bracket_failure_is_folded_into_session_failures(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        from tests.sandbox.mutating._bracketing import (  # private-import-allow: test-suite-internal helper
            BracketFailure,
        )

        client = _client_stub()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()

        descriptor = next(
            entry[2]
            for entry in capture_responses._CAPTURE_DESCRIPTORS
            if entry[2].name == "limit_sell_basic"
        )

        rejection = RuntimeError("SELL place rejected")
        when(capture_responses).bracket_resting_sell(
            ANY, ANY, ANY, ANY, spot_resolver=ANY, account_lookup=ANY
        ).thenReturn(BracketFailure(stage="place", exc=rejection))

        with caplog.at_level(logging.ERROR, logger="sandbox.capture"):
            capture_responses._drive_descriptors(
                cast(SmartbrokerClient, client),
                "P-MUT",
                [("limit", "sell", descriptor)],
                registry,
                session,
            )

        assert len(session.failures) == 1
        failure = session.failures[0]
        assert failure.descriptor == "limit_sell_basic"
        assert failure.stage == "place"
        assert failure.detail == "SELL place rejected"

    def test_filling_descriptor_still_takes_drive_model_path(self) -> None:
        client = _client_stub()
        registry = CleanupRegistry(portfolio_id="P-MUT")
        session = capture_responses.CaptureSession()
        descriptor = _market_descriptor()

        drive_calls: list[str] = []

        def _record_drive(*args: object, **_kw: object) -> None:
            drive_calls.append(cast(str, args[3]))

        when(capture_responses)._drive_model(...).thenAnswer(_record_drive)
        bracket_calls: list[object] = []

        def _record_bracket(*args: object, **_kw: object) -> None:
            bracket_calls.append(args)

        when(capture_responses).bracket_resting_sell(
            ANY, ANY, ANY, ANY, spot_resolver=ANY, account_lookup=ANY
        ).thenAnswer(_record_bracket)

        capture_responses._drive_descriptors(
            cast(SmartbrokerClient, client),
            "P-MUT",
            [("market", "buy", descriptor)],
            registry,
            session,
        )

        assert drive_calls == ["market"]
        assert bracket_calls == []
