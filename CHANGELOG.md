# Changelog

## 0.4.0 - 2026-05-06

### 0.4.0

#### Features

- feat(auth): sbplus auth 2fa create + persist (#<!---->208) @stevenengland (old#217)
- feat(account-transactions): migrate AccountTransactionListFilters to compose Paging @stevenengland (old#205)
- feat(orders): migrate OrderListFilters to Paging, default pageOffset=1 @stevenengland (old#204)
- feat(errors): surface RFC 9457 violations to callers and CLI @stevenengland (old#201)
- feat(positions): introduce Paging model and migrate PositionListFilters to 1-based pagination @stevenengland (old#200)
- feat(cli): surface account identifiers in portfolio detail view @stevenengland (old#191)
- feat(cli): widen --wide for account/market commands and standardise headers (#<!---->179) @stevenengland (old#181)
- feat(cli): widen --wide for trading commands and standardise headers (#<!---->178) @stevenengland (old#180)
- feat(cli): auto-print help on bare sub-group invocation @stevenengland (old#176)
- feat(auth): login picker, sand/prod redirect, and alias support @stevenengland (old#170)
- feat(auth): account prefs alias field + sand/prod singleton guard (#<!---->166) @stevenengland (old#169)

#### Bug Fixes

- fix(cli): preserve nested two_factor when persisting bearer tokens @stevenengland (old#218)

#### Documentation

- docs(api): record swagger pagination gaps @stevenengland (old#203)

#### Maintenance

<details>
<summary>8 changes</summary>
- refactor(models): remove PaginationParams from public surface @stevenengland (old#206)
- refactor(cli,ops): address PRD #<!---->183 capstone findings @stevenengland (old#192)
- refactor(orders): rename account_id to account_number in orders resource @stevenengland (old#190)
- refactor(positions): rename account_id to account_number @stevenengland (old#189)
- refactor(account-transactions): rename account_number to account_id @stevenengland (old#188)
- refactor(cli): address PRD #<!---->177 capstone findings @stevenengland (old#182)
- refactor(sandbox-tests): unify token cache and document tiers @stevenengland (old#175)
- refactor(cli/auth): address PRD #<!---->165 capstone findings @stevenengland (old#171)

</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.3.0...0.4.0

## 0.3.0 - 2026-05-04

### 0.3.0

#### Features

- feat(cli): add positions for-account subcommand @stevenengland (old#161)
- feat(cli): add account-transactions list command (#<!---->152) @stevenengland (old#159)
- feat(cli): add marketstate crypto-prices subcommand @stevenengland (old#157)
- feat(cli): add profile account-numbers command @stevenengland (old#156)
- feat(cli): add health check command @stevenengland (old#155)
- feat(cli): consent prompt, auth list active marker, docs @stevenengland (old#146)
- feat(cli): core env preference - prefs module, login modes, fallback resolution @stevenengland (old#145)
- feat(transport): async wire-dump parity (#<!---->137) @stevenengland (old#139)
- feat(logging): sync wire-dump at -v/-vv/-vvv (#<!---->136) @stevenengland (old#138)
- feat(cli): OAuth environment resolver + drop URL fallback @stevenengland (old#129)
- feat(sandbox): sandbox bootstrap helper — PKCE → cached refresh token via FileTokenCache (#<!---->113) @stevenengland (old#125)
- feat(tests): sandbox harness skeleton @stevenengland (old#117)
- feat(client): make api_key optional on SmartbrokerClient (#<!---->106) @stevenengland (old#116)
- feat(cli): show friendly error when CLI extras are missing @stevenengland (old#76)
- feat(cli): move pagination into resource layer and introduce ListView (#<!---->67) @stevenengland (old#75)
- feat(transport): unify transport layer with pluggable auth policies (#<!---->64) @stevenengland (old#69)
- feat: docs, packaging metadata, build script, and release workflow @stevenengland (old#62)
- feat(cli): Full CLI implementation — Typer + Rich (#<!---->50, #<!---->52, #<!---->53) @stevenengland (old#58)
- feat: setup.cfg polish, curated sub-namespaces, and public-surface test rewrite @stevenengland (old#56)
- refactor: Underscore-prefix rename + curated re-export surface + py.typed + public exceptions module @stevenengland (old#55)

#### Bug Fixes

- fix(auth): persist client_secret + surface session expiry @stevenengland (old#163)
- fix(auth): include client credentials in OAuth refresh form @stevenengland (old#160)
- fix(resources): prefix all B2B endpoints with /b2b/api/v1 base path @stevenengland (old#154)
- fix(PRD): #<!---->126 cleanup — capstone findings @stevenengland (old#133)
- fix(tests): refactor tests to support mockito 2.0.4 @stevenengland (old#119)
- fix(deps): bump actions/checkout from 4 to 6 @[dependabot[bot]](https://github.com/apps/dependabot) (old#35)
- fix(deps): bump actions/download-artifact from 4 to 8 @[dependabot[bot]](https://github.com/apps/dependabot) (old#36)
- fix(deps): bump crazy-max/ghaction-github-labeler from 5.1.0 to 6.0.0 @[dependabot[bot]](https://github.com/apps/dependabot) (old#37)
- fix(deps): bump release-drafter/release-drafter from 6 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#38)
- fix(deps): bump actions/setup-python from 5 to 6 @[dependabot[bot]](https://github.com/apps/dependabot) (old#73)
- fix(deps): bump peter-evans/create-pull-request from 7 to 8 @[dependabot[bot]](https://github.com/apps/dependabot) (old#70)
- fix(deps): bump actions/upload-artifact from 4 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#39)

#### Documentation

- docs(sandbox): add mutating tier design-doc placeholder (#<!---->108) @stevenengland (old#120)

#### Maintenance

<details>
<summary>16 changes</summary>
- test(sandbox): add readonly sandbox tier — one test per resource (#<!---->115) @stevenengland (old#132)
- feat(sandbox): reachability tier + outage skip-not-fail (#<!---->114) @stevenengland (old#131)
- test(sandbox): add sandbox_reachability PKCE round-trip test @stevenengland (old#130)
- test(e2e): WireMock CLI E2E — auth + modifications (#<!---->112) @stevenengland (old#124)
- test(e2e): WireMock CLI E2E for tradeability and transactions (#<!---->111) @stevenengland (old#123)
- test(e2e): add WireMock CLI E2Es for orders and cost-report (#<!---->110) @stevenengland (old#122)
- test(e2e): WireMock CLI E2Es for portfolios and positions (#<!---->109) @stevenengland (old#121)
- refactor(two-factor): poll state machine + thin sync/async drivers (#<!---->84) @stevenengland (old#92)
- refactor(orders): thin-dispatch via _orders_requests (#<!---->83) @stevenengland (old#91)
- refactor(positions): thin-dispatch via _positions_requests (#<!---->82) @stevenengland (old#90)
- refactor(order-modifications): thin-dispatch via _order_modifications_requests (#<!---->81) @stevenengland (old#89)
- refactor(transactions): thin-dispatch via _transactions_requests and _account_transactions_requests (#<!---->80) @stevenengland (old#88)
- refactor(cost-report): thin-dispatch via _cost_report_requests (#<!---->79) @stevenengland (old#87)
- refactor(resources): thin-dispatch for health/profile/marketstate/tradeability (#<!---->78) @stevenengland (old#86)
- refactor(portfolios): extract sync-pure request helpers (#<!---->77) @stevenengland (old#85)
- refactor(arch): 2FA-protected request primitive (deep module) @stevenengland (old#71)
</details>
#### Dependencies
<details>
<summary>7 changes</summary>
- fix(deps): bump actions/checkout from 4 to 6 @[dependabot[bot]](https://github.com/apps/dependabot) (old#35)
- fix(deps): bump actions/download-artifact from 4 to 8 @[dependabot[bot]](https://github.com/apps/dependabot) (old#36)
- fix(deps): bump crazy-max/ghaction-github-labeler from 5.1.0 to 6.0.0 @[dependabot[bot]](https://github.com/apps/dependabot) (old#37)
- fix(deps): bump release-drafter/release-drafter from 6 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#38)
- fix(deps): bump actions/setup-python from 5 to 6 @[dependabot[bot]](https://github.com/apps/dependabot) (old#73)
- fix(deps): bump peter-evans/create-pull-request from 7 to 8 @[dependabot[bot]](https://github.com/apps/dependabot) (old#70)
- fix(deps): bump actions/upload-artifact from 4 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#39)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/...0.3.0