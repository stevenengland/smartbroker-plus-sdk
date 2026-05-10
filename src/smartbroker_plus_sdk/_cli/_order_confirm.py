"""Order confirmation prompt helper for place and modify commands."""

import sys

import typer

_NO_CHANGES_MESSAGE = "no changes requested"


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
) -> bool:
    """Print a diff-focused modification summary and ask the user to confirm.

    Args:
        order_data: Current order field values (snake_case keys).
        modification_values: New field values to apply (snake_case keys).
        auto_yes: When ``True``, skips the prompt and returns ``True``.

    Returns:
        ``True`` if the user confirmed (or ``auto_yes`` is set), ``False`` if
        they declined, provided empty input, the diff was empty, or stdin is
        not a TTY.
    """
    if auto_yes:
        return True

    diff_parts = [
        f"{key} {order_data[key]}→{new}"
        for key, new in modification_values.items()
        if key in order_data and order_data[key] != new
    ]

    if not diff_parts:
        typer.echo(_NO_CHANGES_MESSAGE)
        return False

    if not sys.stdin.isatty():
        return False

    order_id = order_data.get("id")
    typer.echo(f"About to modify order {order_id}: {', '.join(diff_parts)}")

    answer = typer_prompt("Proceed? [y/N]", default="")
    return answer.strip().lower() == "y"
