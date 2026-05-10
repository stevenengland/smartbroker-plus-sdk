"""Order confirmation prompt helper for place and modify commands."""

import sys
from enum import Enum

import typer

_NO_CHANGES_MESSAGE = "no changes requested"


class ConfirmResult(Enum):
    """Outcome of a confirm_modification call."""

    CONFIRMED = "confirmed"
    DECLINED = "declined"
    NO_CHANGES = "no_changes"
    NON_TTY = "non_tty"


def _display(field_value: object) -> str:
    return field_value.value if isinstance(field_value, Enum) else str(field_value)


def typer_prompt(text: str, default: str = "") -> str:
    """Thin wrapper around typer.prompt, injectable for testing."""
    return str(typer.prompt(text, default=default))


def confirm_place(order_data: dict[str, object], auto_yes: bool) -> bool:
    """Print a one-line order summary and ask the user to confirm.

    Args:
        order_data: Raw ``orderData`` dict from a calculate response.
        auto_yes: When ``True``, skips the prompt and returns ``True``.

    Returns:
        ``True`` if the user confirmed (or ``auto_yes`` is set), ``False``
        if they declined or provided empty input.
    """
    if auto_yes:
        return True

    if not sys.stdin.isatty():
        return False

    # Canonical keys from CalculatedOrder / CalculatedRealtimeOrder (D3/D4).
    parts = []

    direction = order_data.get("transactionDirection")
    units = order_data.get("numbers")
    isin = order_data.get("isin")
    exchange = order_data.get("exchange")
    model = order_data.get("orderType")

    if direction is not None:
        parts.append(str(direction))
    if units is not None:
        parts.append(str(units))
    if isin is not None:
        parts.append(f"ISIN {isin}")
    if exchange is not None:
        parts.append(f"@ exchange {exchange}")
    if model is not None:
        parts.append(f"model {model}")

    totals = []
    for total_key in ("totalFee", "totalTax", "settleAmount"):
        amount = order_data.get(total_key)
        if amount is not None:
            totals.append(f"{total_key} {amount}")
    if totals:
        parts.append(", ".join(totals))

    typer.echo(f"About to place: {' '.join(parts)}")

    answer = typer_prompt("Proceed? [y/N]", default="")
    return answer.strip().lower() == "y"


def confirm_modification(
    order_data: dict[str, object],
    modification_values: dict[str, object],
    auto_yes: bool,
) -> ConfirmResult:
    """Print a diff-focused modification summary and ask the user to confirm.

    Args:
        order_data: Current order field values (snake_case keys).
        modification_values: New field values to apply (snake_case keys).
        auto_yes: When ``True``, skips the prompt and returns ``ConfirmResult.CONFIRMED``.

    Returns:
        ``ConfirmResult`` indicating whether the user confirmed, declined,
        the diff was empty, or stdin is not a TTY.
    """
    if auto_yes:
        return ConfirmResult.CONFIRMED

    diff_parts = [
        f"{key} {_display(order_data[key])}→{_display(new)}"
        for key, new in modification_values.items()
        if key in order_data and order_data[key] != new
    ]

    if not diff_parts:
        typer.echo(_NO_CHANGES_MESSAGE)
        return ConfirmResult.NO_CHANGES

    if not sys.stdin.isatty():
        return ConfirmResult.NON_TTY

    order_id = order_data.get("id")
    typer.echo(f"About to modify order {order_id}: {', '.join(diff_parts)}")

    answer = typer_prompt("Proceed? [y/N]", default="")
    return (
        ConfirmResult.CONFIRMED
        if answer.strip().lower() == "y"
        else ConfirmResult.DECLINED
    )
