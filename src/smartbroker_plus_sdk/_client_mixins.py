# GENERATED FROM _client_mixins_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Resource accessor mixin for the entry-point clients.

Source of truth for the client resource-accessor mixin and its generated
sync twin in ``_client_mixins.py``. Edit here, then run
``python tools/unasync.py`` to regenerate the twin.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from smartbroker_plus_sdk._two_factor_migration import warn_two_factor_deprecated

if TYPE_CHECKING:
    from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
    from smartbroker_plus_sdk._resources._account_transactions import (
        AccountTransactions,
    )
    from smartbroker_plus_sdk._resources._cost_report import CostReports
    from smartbroker_plus_sdk._resources._exchange_mapping import (
        ExchangeMappingResource,
    )
    from smartbroker_plus_sdk._resources._health import Health
    from smartbroker_plus_sdk._resources._marketstate import Marketstate
    from smartbroker_plus_sdk._resources._order_modifications import (
        OrderModifications,
    )
    from smartbroker_plus_sdk._resources._orders import Orders
    from smartbroker_plus_sdk._resources._portfolios import Portfolios
    from smartbroker_plus_sdk._resources._positions import Positions
    from smartbroker_plus_sdk._resources._profile import Profile
    from smartbroker_plus_sdk._resources._tradeability import Tradeability
    from smartbroker_plus_sdk._resources._transactions import (
        TransactionsResource,
    )


class _SyncClientResourcesMixin:  # noqa: WPS214
    """Groups all resource accessor properties for the client."""

    _orders: Orders
    _portfolios: Portfolios
    _positions: Positions
    _tradeability: Tradeability
    _cost_report: CostReports
    _account_transactions: AccountTransactions
    _order_modifications: OrderModifications
    _marketstate: Marketstate
    _profile: Profile
    _health: Health
    _exchange_mapping: ExchangeMappingResource
    _transactions: TransactionsResource
    _two_factor: TwoFactorClient

    @property
    def orders(self) -> Orders:
        """Access the Orders resource."""
        return self._orders

    @property
    def portfolios(self) -> Portfolios:
        """Access the Portfolios resource."""
        return self._portfolios

    @property
    def positions(self) -> Positions:
        """Access the Positions resource."""
        return self._positions

    @property
    def tradeability(self) -> Tradeability:
        """Access the Tradeability resource."""
        return self._tradeability

    @property
    def cost_report(self) -> CostReports:
        """Access the Cost Reports resource."""
        return self._cost_report

    @property
    def account_transactions(self) -> AccountTransactions:
        """Access the Account Transactions resource."""
        return self._account_transactions

    @property
    def order_modifications(self) -> OrderModifications:
        """Access the Order Modifications resource."""
        return self._order_modifications

    @property
    def marketstate(self) -> Marketstate:
        """Access the Marketstate resource."""
        return self._marketstate

    @property
    def profile(self) -> Profile:
        """Access the Profile resource."""
        return self._profile

    @property
    def health(self) -> Health:
        """Access the Health resource."""
        return self._health

    @property
    def exchange_mapping(self) -> ExchangeMappingResource:
        """Access the Exchange Mapping resource."""
        return self._exchange_mapping

    @property
    def transactions(self) -> TransactionsResource:
        """Access the Transactions resource."""
        return self._transactions

    @property
    def two_factor(self) -> TwoFactorClient:
        """Access the TwoFactor resource.

        Deprecated: the second factor moves into the login flow and this
        resource is removed in 1.0. Access emits a ``DeprecationWarning``
        once the migration switch is off.
        """
        warn_two_factor_deprecated()
        return self._two_factor


# Flavor-neutral alias that the entry-point client imports as its base,
# keeping _client.py off a module-private name across the module boundary.
ClientResourcesMixin = _SyncClientResourcesMixin
