# Changelog

## [Unreleased]

### Changed

- **Orders resource consolidated behind a unified facade** (`client.orders`).
  The previous split into `client.orders` (V1 god-module) and `client.orders_v2`
  has been replaced by a single `Orders`/`AsyncOrders` class with seven
  intent-shaped methods: `list`, `get`, `calculate`, `calculate_realtime`,
  `place`, `place_realtime`, `cancel`. V1/V2 routing is transparent based on
  the `scope` and `include_partial_executions` parameters passed to `list`.

### Removed

- `client.orders_v2` property removed from `SmartbrokerClient` and
  `AsyncSmartbrokerClient`.
- Old method names (`calculate_order`, `get_order`, `get_open_orders`,
  `cancel_order`, etc.) removed from the Orders resource.
- Internal modules `_orders_v2.py` and `_orders_common.py` deleted.
  `OrderListFilters` is now exported from `_orders_requests.py`.