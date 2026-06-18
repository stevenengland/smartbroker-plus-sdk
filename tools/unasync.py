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
import re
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
# ``asyncio`` is deliberately absent: a bare NAME token would rewrite every
# ``asyncio.*`` (e.g. ``asyncio.Lock`` -> ``time.Lock``). Only the sleep
# primitive is mechanised, surgically, by ``_mechanise_asyncio_sleep``.
_GENERIC_TOKENS: dict[str, str] = {
    "handle_async_request": "handle_request",
    "aclose": "close",
    "aread": "read",
    "AsyncClient": "Client",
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
    "AsyncTwoFactorClient": "TwoFactorClient",
    "AsyncTwoFactorTokenSource": "TwoFactorTokenSource",
    "AsyncOAuthClient": "OAuthClient",
    "AsyncTwoFactorProvider": "TwoFactorProvider",
    "AsyncApiKeyBearerPolicy": "ApiKeyBearerPolicy",
    "AsyncBearerOnlyPolicy": "BearerOnlyPolicy",
    "AsyncNoAuthPolicy": "NoAuthPolicy",
    "_AsyncClientResourcesMixin": "_SyncClientResourcesMixin",
}

# Module-path renames. An unasync'd source that imports a converted sibling's
# async class names the ``_*_async`` module directly; its twin must point at
# the generated ``_*`` twin instead. The class rename alone is not enough --
# the module segment is itself a NAME token that has to be rewritten.
_MODULE_PATH_TOKENS: dict[str, str] = {
    "_two_factor_async": "_two_factor",
    "_orders_async": "_orders",
    "_portfolios_async": "_portfolios",
    "_positions_async": "_positions",
    "_tradeability_async": "_tradeability",
    "_cost_report_async": "_cost_report",
    "_account_transactions_async": "_account_transactions",
    "_order_modifications_async": "_order_modifications",
    "_marketstate_async": "_marketstate",
    "_profile_async": "_profile",
    "_health_async": "_health",
    "_exchange_mapping_async": "_exchange_mapping",
    "_transactions_async": "_transactions",
}

TOKEN_REPLACEMENTS: dict[str, str] = {
    **_GENERIC_TOKENS,
    **_PER_RESOURCE_TOKENS,
    **_MODULE_PATH_TOKENS,
}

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
    (
        "src/smartbroker_plus_sdk/_auth/_two_factor_token_source_async.py",
        "src/smartbroker_plus_sdk/_auth/_two_factor_token_source.py",
    ),
    (
        "src/smartbroker_plus_sdk/_auth/_oauth_async.py",
        "src/smartbroker_plus_sdk/_auth/_oauth.py",
    ),
    (
        "src/smartbroker_plus_sdk/_auth/_two_factor_async.py",
        "src/smartbroker_plus_sdk/_auth/_two_factor.py",
    ),
    (
        "src/smartbroker_plus_sdk/_transport/_auth_policy_impls_async.py",
        "src/smartbroker_plus_sdk/_transport/_auth_policy_impls.py",
    ),
    (
        "src/smartbroker_plus_sdk/_client_mixins_async.py",
        "src/smartbroker_plus_sdk/_client_mixins.py",
    ),
]

HEADER_TEMPLATE = (
    "# GENERATED FROM {source_name} — DO NOT EDIT.\n"
    "# Run `python tools/unasync.py` to regenerate after editing the source.\n"
)

# Top-level ``import <module>`` lines (no indentation, alias, or trailing
# comment); used to drop the redundant import the sleep rewrite can produce.
_PLAIN_IMPORT = re.compile(r"import [\w.]+")


def _coding_neighbor(
    tokens: list[tokenize_rt.Token], start: int, step: int
) -> int | None:
    """Index of the nearest coding token from ``start`` along ``step``.

    Skips whitespace and comment tokens; returns ``None`` past either end.
    """
    i = start + step
    while 0 <= i < len(tokens):
        if tokens[i].name not in tokenize_rt.NON_CODING_TOKENS:
            return i
        i += step
    return None


def _mechanise_asyncio_sleep(
    tokens: list[tokenize_rt.Token],
) -> list[tokenize_rt.Token]:
    """Rewrite ``asyncio.sleep`` to ``time.sleep`` and ``import asyncio`` to
    ``import time`` in place, leaving every other ``asyncio.*`` untouched.

    ``unasync`` rewrites bare NAME tokens, so a generic ``asyncio`` -> ``time``
    replacement would also turn e.g. ``asyncio.Lock`` into the nonexistent
    ``time.Lock``. Mechanising only the sleep primitive lets any other
    ``asyncio`` reference survive into the twin, where it fails the build
    loudly instead of silently generating broken sync code.
    """
    for i, token in enumerate(tokens):
        if token.name != "NAME" or token.src != "asyncio":
            continue
        prev_i = _coding_neighbor(tokens, i, -1)
        dot_i = _coding_neighbor(tokens, i, 1)
        attr_i = _coding_neighbor(tokens, dot_i, 1) if dot_i is not None else None
        is_import = prev_i is not None and tokens[prev_i].src == "import"
        is_sleep = (
            dot_i is not None
            and tokens[dot_i].src == "."
            and attr_i is not None
            and tokens[attr_i].src == "sleep"
        )
        if is_import or is_sleep:
            tokens[i] = token._replace(src="time")
    return tokens


def _dedupe_module_imports(source: str) -> str:
    """Drop repeated top-level ``import <module>`` lines, keeping the last.

    Mechanising ``import asyncio`` to ``import time`` can collide with an
    existing ``import time``; keeping the last occurrence removes the redundant
    line without disturbing the order of the surviving imports.
    """
    lines = source.splitlines(keepends=True)
    remaining: dict[str, int] = {}
    for line in lines:
        key = line.rstrip("\n")
        if _PLAIN_IMPORT.fullmatch(key):
            remaining[key] = remaining.get(key, 0) + 1
    kept: list[str] = []
    for line in lines:
        key = line.rstrip("\n")
        if _PLAIN_IMPORT.fullmatch(key) and remaining[key] > 1:
            remaining[key] -= 1
            continue
        kept.append(line)
    return "".join(kept)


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
    converted = _mechanise_asyncio_sleep(list(rule._unasync_tokens(tokens)))
    body = _dedupe_module_imports(tokenize_rt.tokens_to_src(converted))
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
