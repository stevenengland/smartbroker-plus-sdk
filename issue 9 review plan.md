# Issue 9 Review Plan

## Phase 1 - Change Review

1. **What** - Add model-level validation rules for order-type-specific required fields in the request models.
   **Why** - The request model docstrings claim several fields are required by order type or direction, but the current schema does not enforce those invariants. Invalid payload combinations can pass local validation and fail only at API runtime.
   **Priority** - high
   **Evidence** - [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L28), [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L75), [tests/models/test_orders.py](tests/models/test_orders.py#L149)

2. **What** - Add negative tests that assert each invalid order variant is rejected (for example LIMIT without limit, STOP_LIMIT without stop_limit, TRAILING_STOP_LOSS without trailing_stop or trailing_stop_type, SELL without custody_country where required).
   **Why** - Current tests mainly verify serialization shape and missing base required fields, not business-rule validation for order variants. This leaves a coverage gap against the issue acceptance criteria.
   **Priority** - high
   **Evidence** - [tests/models/test_orders.py](tests/models/test_orders.py#L135), [tests/models/test_orders.py](tests/models/test_orders.py#L210)

3. **What** - Remove newly introduced noqa suppressions and refactor names/aliases so linting passes without suppression comments.
   **Why** - Repository instructions explicitly disallow noqa and type-ignore suppressions. Keeping these in staged code creates a policy and maintainability regression.
   **Priority** - high
   **Evidence** - [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L68), [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L167), [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L292)

4. **What** - Confirm and lock down the exact API key casing for exante request identifier fields against official Swagger, then add a regression test that would fail on wrong casing.
   **Why** - The alias currently uses exanteRequestid. If vendor payloads use a different casing, deserialization will silently break. Current fixtures mirror the same assumption, so tests may not detect a mismatch.
   **Priority** - medium
   **Evidence** - [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L134), [src/smartbroker_plus_api/models/orders.py](src/smartbroker_plus_api/models/orders.py#L184), [tests/models/test_orders.py](tests/models/test_orders.py#L75), [tests/resources/test_orders.py](tests/resources/test_orders.py#L40)

5. **What** - Add a guard for portfolio_id path safety in resource methods (either strict identifier validation or URL encoding before path interpolation).
   **Why** - The path is currently built by direct string interpolation. Encoding/validation is a low-cost hardening step and prevents malformed path segments from producing incorrect endpoint URLs.
   **Priority** - medium
   **Evidence** - [src/smartbroker_plus_api/resources/orders.py](src/smartbroker_plus_api/resources/orders.py#L14), [src/smartbroker_plus_api/resources/orders.py](src/smartbroker_plus_api/resources/orders.py#L18)

## Phase 2 - Test Compaction

6. **What** - Parametrize duplicated sync/async resource test shapes across basic vs realtime and path-verification vs typed-response checks.
   **Why** - The current resource test file repeats nearly identical setup, request construction, and assertions for four sync cases and four async cases. Parametrization can significantly reduce file size while preserving all scenarios.
   **Priority** - medium
   **Evidence** - [tests/resources/test_orders.py](tests/resources/test_orders.py#L101), [tests/resources/test_orders.py](tests/resources/test_orders.py#L154), [tests/resources/test_orders.py](tests/resources/test_orders.py#L216), [tests/resources/test_orders.py](tests/resources/test_orders.py#L270)

7. **What** - Extract shared request-object fixtures/builders for OrderRequest and RealtimeOrderRequest used in resource tests.
   **Why** - Request construction is duplicated in multiple tests. A fixture keeps all request defaults in one place and lowers maintenance cost when request shape evolves.
   **Priority** - medium
   **Evidence** - [tests/resources/test_orders.py](tests/resources/test_orders.py#L114), [tests/resources/test_orders.py](tests/resources/test_orders.py#L142), [tests/resources/test_orders.py](tests/resources/test_orders.py#L167), [tests/resources/test_orders.py](tests/resources/test_orders.py#L196), [tests/resources/test_orders.py](tests/resources/test_orders.py#L229), [tests/resources/test_orders.py](tests/resources/test_orders.py#L259), [tests/resources/test_orders.py](tests/resources/test_orders.py#L285), [tests/resources/test_orders.py](tests/resources/test_orders.py#L314)

8. **What** - Consolidate duplicate imports and helper patterns in model tests, including the split import blocks from the same module and repeated round-trip test bodies.
   **Why** - This is low-risk compaction that reduces noise and keeps focus on behavior-specific assertions.
   **Priority** - low
   **Evidence** - [tests/models/test_orders.py](tests/models/test_orders.py#L16), [tests/models/test_orders.py](tests/models/test_orders.py#L26), [tests/models/test_orders.py](tests/models/test_orders.py#L274), [tests/models/test_orders.py](tests/models/test_orders.py#L333), [tests/models/test_orders.py](tests/models/test_orders.py#L533)

9. **What** - Merge tiny related wrapper tests into parametrized tables (for CalculationResponse and CalculationRealtimeResponse wrappers, and for create-wrapper request models) while retaining each assertion.
   **Why** - Multiple tests differ only in model type and one or two expected checks. Table-driven tests preserve coverage with fewer lines and clearer scenario IDs.
   **Priority** - low
   **Evidence** - [tests/models/test_orders.py](tests/models/test_orders.py#L345), [tests/models/test_orders.py](tests/models/test_orders.py#L405), [tests/models/test_orders.py](tests/models/test_orders.py#L423), [tests/models/test_orders.py](tests/models/test_orders.py#L438)

Summary: high 3, medium 4, low 2.
