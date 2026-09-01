"""Resource accessor mixin for the entry-point clients.

Source of truth for the client resource-accessor mixin and its generated
sync twin in ``_client_mixins.py``. Edit here, then run
``python tools/unasync.py`` to regenerate the twin.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from smartbroker_plus_sdk._two_factor_migration import warn_two_factor_deprecated

if TYPE_CHECKING:
    from smartbroker_plus_sdk._auth._two_factor_async import AsyncTwoFactorClient
    from smartbroker_plus_sdk._resources._account_transactions_async import (
        AsyncAccountTransactions,
    )
    from smartbroker_plus_sdk._resources._cost_report_async import AsyncCostReports
    from smartbroker_plus_sdk._resources._exchange_mapping_async import (
        AsyncExchangeMappingResource,
    )
    from smartbroker_plus_sdk._resources._health_async import AsyncHealth
    from smartbroker_plus_sdk._resources._marketstate_async import AsyncMarketstate
    from smartbroker_plus_sdk._resources._order_modifications_async import (
        AsyncOrderModifications,
    )
    from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
    from smartbroker_plus_sdk._resources._portfolios_async import AsyncPortfolios
    from smartbroker_plus_sdk._resources._positions_async import AsyncPositions
    from smartbroker_plus_sdk._resources._profile_async import AsyncProfile
    from smartbroker_plus_sdk._resources._tradeability_async import AsyncTradeability
    from smartbroker_plus_sdk._resources._transactions_async import (
        AsyncTransactionsResource,
    )


class _AsyncClientResourcesMixin:  # noqa: WPS214
    """Groups all resource accessor properties for the client."""

    _orders: AsyncOrders
    _portfolios: AsyncPortfolios
    _positions: AsyncPositions
    _tradeability: AsyncTradeability
    _cost_report: AsyncCostReports
    _account_transactions: AsyncAccountTransactions
    _order_modifications: AsyncOrderModifications
    _marketstate: AsyncMarketstate
    _profile: AsyncProfile
    _health: AsyncHealth
    _exchange_mapping: AsyncExchangeMappingResource
    _transactions: AsyncTransactionsResource
    _two_factor: AsyncTwoFactorClient

    @property
    def orders(self) -> AsyncOrders:
        """Access the Orders resource."""
        return self._orders

    @property
    def portfolios(self) -> AsyncPortfolios:
        """Access the Portfolios resource."""
        return self._portfolios

    @property
    def positions(self) -> AsyncPositions:
        """Access the Positions resource."""
        return self._positions

    @property
    def tradeability(self) -> AsyncTradeability:
        """Access the Tradeability resource."""
        return self._tradeability

    @property
    def cost_report(self) -> AsyncCostReports:
        """Access the Cost Reports resource."""
        return self._cost_report

    @property
    def account_transactions(self) -> AsyncAccountTransactions:
        """Access the Account Transactions resource."""
        return self._account_transactions

    @property
    def order_modifications(self) -> AsyncOrderModifications:
        """Access the Order Modifications resource."""
        return self._order_modifications

    @property
    def marketstate(self) -> AsyncMarketstate:
        """Access the Marketstate resource."""
        return self._marketstate

    @property
    def profile(self) -> AsyncProfile:
        """Access the Profile resource."""
        return self._profile

    @property
    def health(self) -> AsyncHealth:
        """Access the Health resource."""
        return self._health

    @property
    def exchange_mapping(self) -> AsyncExchangeMappingResource:
        """Access the Exchange Mapping resource."""
        return self._exchange_mapping

    @property
    def transactions(self) -> AsyncTransactionsResource:
        """Access the Transactions resource."""
        return self._transactions

    @property
    def two_factor(self) -> AsyncTwoFactorClient:
        """Access the TwoFactor resource.

        Deprecated: the second factor moves into the login flow and this
        resource is removed in 1.0. Access emits a ``DeprecationWarning``
        once the migration switch is off.
        """
        warn_two_factor_deprecated()
        return self._two_factor


# Flavor-neutral alias that the entry-point client imports as its base,
# keeping _client.py off a module-private name across the module boundary.
ClientResourcesMixin = _AsyncClientResourcesMixin
