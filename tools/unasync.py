"""Regenerate committed sync twins from their ``_*_async.py`` sources.

Default mode rewrites every registered sync twin byte-identical to the
output of running its async source through ``unasync`` (plus the mandated
``DO NOT EDIT`` header). ``--check`` mode verifies the twins are current
without writing, naming any stale file so CI and the pre-commit hook can
fail fast.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

# Running this file as ``python tools/unasync.py`` puts its own directory on
# ``sys.path[0]``; the third-party ``unasync`` import below would then bind to
# this module instead of the installed package. Drop the script directory first.
sys.path[:] = [
    entry
    for entry in sys.path
    if entry not in {"", str(pathlib.Path(__file__).resolve().parent)}
]

import tokenize_rt
import unasync

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

# Token-replacement map layered on top of unasync's built-in defaults.
#
# Generic transport/httpx tokens shared by every twin; these rarely change.
_GENERIC_TOKENS: dict[str, str] = {
    "handle_async_request": "handle_request",
    "aclose": "close",
    "aread": "read",
    "AsyncBaseTransport": "BaseTransport",
    "AsyncHttpTransport": "HttpTransport",
    "AsyncGuardedResourceMixin": "GuardedResourceMixin",
    "AsyncTwoFactorGuardedHttpTransport": "TwoFactorGuardedHttpTransport",
    "AsyncRefresher": "Refresher",
}

# Per-resource class renames; one entry is appended when each conversion
# lands. Names must stay globally unique: this map applies to every pair, so
# a collision here would silently rewrite an unrelated twin.
_PER_RESOURCE_TOKENS: dict[str, str] = {
    "AsyncLoggingTransport": "LoggingTransport",
    "AsyncPositions": "Positions",
    "AsyncProfile": "Profile",
    "AsyncHealth": "Health",
    "AsyncMarketstate": "Marketstate",
    "AsyncExchangeMappingResource": "ExchangeMappingResource",
    "AsyncAccountTransactions": "AccountTransactions",
    "AsyncTransactionsResource": "TransactionsResource",
    "AsyncCostReports": "CostReports",
    "AsyncTradeability": "Tradeability",
    "AsyncPortfolios": "Portfolios",
    "AsyncOrderModifications": "OrderModifications",
    "AsyncOrders": "Orders",
}

TOKEN_REPLACEMENTS: dict[str, str] = {**_GENERIC_TOKENS, **_PER_RESOURCE_TOKENS}

# Async->sync relative path pairs; appended as conversions land.
PAIRS: list[tuple[str, str]] = [
    (
        "src/smartbroker_plus_sdk/_transport/_logging_transport_async.py",
        "src/smartbroker_plus_sdk/_transport/_logging_transport.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_positions_async.py",
        "src/smartbroker_plus_sdk/_resources/_positions.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_profile_async.py",
        "src/smartbroker_plus_sdk/_resources/_profile.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_health_async.py",
        "src/smartbroker_plus_sdk/_resources/_health.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_marketstate_async.py",
        "src/smartbroker_plus_sdk/_resources/_marketstate.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_exchange_mapping_async.py",
        "src/smartbroker_plus_sdk/_resources/_exchange_mapping.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_account_transactions_async.py",
        "src/smartbroker_plus_sdk/_resources/_account_transactions.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_transactions_async.py",
        "src/smartbroker_plus_sdk/_resources/_transactions.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_cost_report_async.py",
        "src/smartbroker_plus_sdk/_resources/_cost_report.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_tradeability_async.py",
        "src/smartbroker_plus_sdk/_resources/_tradeability.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_portfolios_async.py",
        "src/smartbroker_plus_sdk/_resources/_portfolios.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_order_modifications_async.py",
        "src/smartbroker_plus_sdk/_resources/_order_modifications.py",
    ),
    (
        "src/smartbroker_plus_sdk/_resources/_orders_async.py",
        "src/smartbroker_plus_sdk/_resources/_orders.py",
    ),
]

HEADER_TEMPLATE = (
    "# GENERATED FROM {source_name} — DO NOT EDIT.\n"
    "# Run `python tools/unasync.py` to regenerate after editing the source.\n"
)


def render_sync(async_text: str, source_name: str) -> str:
    """Render the sync twin for ``async_text`` with the mandated header.

    Args:
        async_text: Source text of the ``_*_async.py`` file.
        source_name: Bare file name of the source, for the header marker.

    Returns:
        The generated sync text, header included.
    """
    rule = unasync.Rule(
        fromdir="x",
        todir="x",
        additional_replacements=TOKEN_REPLACEMENTS,
    )
    tokens = tokenize_rt.src_to_tokens(async_text)
    body = tokenize_rt.tokens_to_src(rule._unasync_tokens(tokens))
    return HEADER_TEMPLATE.format(source_name=source_name) + body


def regenerate(
    pairs: list[tuple[str, str]] | None = None,
    root: pathlib.Path | None = None,
    *,
    check: bool = False,
) -> list[str]:
    """Render every twin; write it, or in check mode collect stale paths.

    Args:
        pairs: Async->sync relative path pairs; ``PAIRS`` when ``None``.
        root: Repository root; ``REPO_ROOT`` when ``None``.
        check: When true, do not write; collect drifted twins instead.

    Returns:
        Relative paths of stale twins (empty unless ``check`` is set).
    """
    pairs = PAIRS if pairs is None else pairs
    root = REPO_ROOT if root is None else root
    stale: list[str] = []
    for async_rel, sync_rel in pairs:
        source = root / async_rel
        rendered = render_sync(
            source.read_text(encoding="utf-8"),
            pathlib.Path(async_rel).name,
        )
        target = root / sync_rel
        if check:
            current = target.read_text(encoding="utf-8") if target.exists() else None
            if current != rendered:
                stale.append(sync_rel)
        else:
            target.write_text(rendered, encoding="utf-8", newline="\n")
    return stale


def main(argv: list[str] | None = None) -> int:
    """Write twins, or verify them with ``--check``.

    Args:
        argv: Argument vector; ``sys.argv[1:]`` when ``None``.

    Returns:
        Process exit code: ``0`` on success, ``1`` if twins are stale.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify twins are current without writing; fail if stale",
    )
    args = parser.parse_args(argv)
    if args.check:
        stale = regenerate(check=True)
        if stale:
            for sync_rel in stale:
                print(sync_rel, file=sys.stderr)
            return 1
        return 0
    regenerate(check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
