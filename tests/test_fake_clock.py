"""The fake clock judges a wait the way the code under test sets its deadline."""

from tests._fake_clock import FakeClock

# A start where start + 10.0 rounds down: subtracting the start back out of
# the deadline's reading leaves a few ulps short of ten seconds.
_ROUNDS_DOWN = 247.63029439489858
_SLICE = 0.25


def _wait_out(clock: FakeClock, delay: float) -> None:
    deadline = clock.monotonic() + delay
    while clock.monotonic() < deadline:
        clock.sleep(min(_SLICE, deadline - clock.monotonic()))


def test_a_deadline_the_code_waited_out_reads_as_passed() -> None:
    clock = FakeClock(_ROUNDS_DOWN)

    _wait_out(clock, 10.0)

    assert clock.has_passed(10.0)


def test_a_wait_stopped_short_does_not_read_as_passed() -> None:
    clock = FakeClock(_ROUNDS_DOWN)

    _wait_out(clock, 9.5)

    assert not clock.has_passed(10.0)
