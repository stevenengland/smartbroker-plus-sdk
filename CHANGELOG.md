# Changelog

## 1.2.0 - 2026-12-06

### 1.2.0

#### Features

- feat(auth): bind application-written token rows and say what logout leaves open @stevenengland (old#920)

#### Bug Fixes

- fix(auth): limit the near-end session warning per process @stevenengland (old#925)

#### Documentation

- docs: plain-English user docs, starting with the README @stevenengland (old#932)

#### Maintenance

- ci: lint workflows and shell scripts with actionlint and shellcheck @stevenengland (old#926)
- ci(changelog): fix the changelog run on PHP 8.6 and allow backfills @stevenengland (old#912)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/1.1.0...1.2.0

## 1.1.0 - 2026-12-03

### 1.1.0

#### Features

- test: reach the SDK through its public surface only (#<!---->702) @stevenengland (old#855)

#### Bug Fixes

- fix(cli): bind each cached token pair to the issuer that minted it @stevenengland (old#903)
- fix(cli): refuse a conflicting selector before an auth command touches the cache @stevenengland (old#901)
- fix(cli): retry after re-login as the credential just logged in again @stevenengland (old#899)
- fix(cli): keep a rotated client secret through ended sessions and overlapping refreshes @stevenengland (old#905)
- fix(skill): make the redaction filter fail closed on input, kept strings, keys and the properties bag @stevenengland (old#873)
- fix(cli): write plain JSON when stdout is not a terminal @stevenengland (old#874)
- fix(cli): judge OAuth callbacks by state first and ignore ones without it @stevenengland (old#876)
- fix(cli): refresh a cached credential only at its stored issuer @stevenengland (old#878)

#### Maintenance

<details>
<summary>8 changes</summary>
- test: make main pass its own commit hooks again @stevenengland (old#908)
- refactor(cli): bind each cached credential's target, token and secret @stevenengland (old#906)
- refactor(cli): carry the issuer check as a CheckedTarget @stevenengland (old#902)
- ci(release): let a test release step past a deleted .devN number @stevenengland (old#900)
- ci(security): pin the scan job to Python 3.12 @stevenengland (old#907)
- refactor(tests): split the Python files over 1000 lines @stevenengland (old#904)
- test(sandbox): remove raw capture responses when the capture ends @stevenengland (old#877)
- ci(release): isolate the build job, dispatch test releases, publish through environments @stevenengland (old#879)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/1.0.1...1.1.0
## 1.0.1 - 2026-11-26

### 1.0.1

#### Features

- feat!: cut 1.0 — retire the 2FA and transaction-service surface, track the session lifetime (#<!---->833) @stevenengland (old#845)

#### Bug Fixes

- fix(e2e): expect exit 11 on an expired session and release 1.0.1 @stevenengland (old#846)
- fix(cli): resolve the client secret on the pkce fallback after logout (#<!---->828) @stevenengland (old#829)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.16.0...1.0.1

## 0.16.0 - 2026-10-30

### 0.16.0

* No changes

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.15.0...0.16.0

## 0.15.0 - 2026-10-27

### 0.15.0

* No changes

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.14.0...0.15.0

## 0.14.0 - 2026-10-13

### 0.14.0

#### Features

- feat(errors): expose the wire status and the final attempt on the error surface @stevenengland (old#804)

#### Bug Fixes

- fix(deps): update dependency pydantic to >=2.13.5 @stevenengland (old#796)
- fix(devcontainer): make the contributor bootstrap portable @stevenengland (old#794)

#### Documentation

- docs: make first-use guidance executable and true (#<!---->653) @stevenengland (old#789)

#### Maintenance

- test: name the encoding on every text call under tests/ and tools/ @stevenengland (old#793)

#### Dependencies

- fix(deps): update dependency pydantic to >=2.13.5 @stevenengland (old#796)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.13.0...0.14.0

## 0.13.0 - 2026-09-02

### 0.13.0

#### Maintenance

- refactor(2fa): prepare the dormant deprecation and stand-down branches (#<!---->650) @stevenengland (old#786)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.12.0...0.13.0

## 0.12.0 - 2026-08-25

### 0.12.0

* No changes

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.11.1...0.12.0

## 0.11.1 - 2026-08-17

### 0.11.1

#### Maintenance

- test(cli): pin the render console against the ambient terminal @stevenengland (old#747)
- test(sandbox): survive a closed venue, and confirm the open one @stevenengland (old#708)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.11.0...0.11.1

## 0.11.0 - 2026-08-15

### 0.11.0

#### Bug Fixes

- fix(auth): resolve production endpoints and redirect URI per environment @stevenengland (old#722)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.10.0...0.11.0

## 0.10.0 - 2026-08-15

### 0.10.0

#### Features

- feat(resources): page-level iteration across the paged resources @stevenengland (old#716)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.9.0...0.10.0

## 0.9.0 - 2026-08-15

### 0.9.0

#### Features

- feat(models): accept the undefined order validity type @stevenengland (old#645)
- feat: report OAuth failures truthfully and complete a login on split loopback @stevenengland (old#627)

#### Bug Fixes

- fix(auth): persist refresh-token rotations to the credential store @stevenengland (old#698)
- fix(models): reject a sell order request without a custody country (#<!---->607) @stevenengland (old#642)
- fix(auth): migrate legacy aliases before the login singleton and alias decisions @stevenengland (old#635)
- fix(tests): the mutating sandbox tier's timeouts, 2FA interactivity and teardown @stevenengland (old#628)

#### Maintenance

<details>
<summary>13 changes</summary>
- refactor(tests): state the stub credentials once for the resource tests @stevenengland (old#678)
- test(sandbox): probe v2 transactions and order-by-id in the sandbox (#<!---->602) @stevenengland (old#661)
- ci: add slice to the shared label taxonomy @stevenengland (old#663)
- ci: adopt the shared label taxonomy @stevenengland (old#662)
- ci: grant the labeler read access to the repository @stevenengland (old#660)
- ci: declare the workflow labels and regroup label colours by family @stevenengland (old#659)
- ci(security): pin third-party actions to commit shas and guard the invariant (#<!---->640) @stevenengland (old#643)
- test(sandbox): pin the marketstate crypto-only scope in the readonly tier and the docstrings (#<!---->638) @stevenengland (old#641)
- refactor(transport): collapse the 2FA-guarded request into the guard (#<!---->577) @stevenengland (old#636)
- ci: scan for credentials at commit time and in the security workflow @stevenengland (old#634)
- ci(deps): make renovate own the compiled lock and gate it in ci (#<!---->619, #<!---->620) @stevenengland (old#629)
- test: stop the harness writing stale and real credentials to the token cache @stevenengland (old#625)
- test(sandbox): send validityType on the cost-report calculate probe @stevenengland (old#624)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.8.0...0.9.0
## 0.8.0 - 2026-06-23
### 0.8.0
#### Features
- feat(auth): add CachedToken.from_token_response converter (#<!---->569) @stevenengland (old#570)
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.7.0...0.8.0
## 0.7.0 - 2026-06-19
### 0.7.0
#### Features
- feat(2fa): add on_pending callback and injectable clock seams @stevenengland (old#563)
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.6.0...0.7.0

## 0.6.0 - 2026-06-19

### 0.6.0

#### Features

- feat(2fa): raise TwoFactorApprovalTimeoutError on approval timeout @stevenengland (old#555)

#### Bug Fixes

- fix(deps): bump actions/checkout from 6 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#554)

#### Dependencies

- fix(deps): bump actions/checkout from 6 to 7 @[dependabot[bot]](https://github.com/apps/dependabot) (old#554)

**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.5.2...0.6.0

## 0.5.2 - 2026-06-18

### 0.5.2

#### Documentation

- docs(decisions): mark unasync parity ADR as implemented @stevenengland (old#549)

#### Maintenance

<details>
<summary>16 changes</summary>
- test(transport): spike httpx client parity, confirm HttpTransport stays twin @stevenengland (old#548)
- refactor(client): generate resource-wiring mixins sync twin from async source @stevenengland (old#547)
- refactor(transport): convert concrete auth policies to unasync pair @stevenengland (old#545)
- refactor(two-factor): register provider Protocol rename in unasync token map @stevenengland (old#544)
- refactor(two-factor): generate TwoFactorClient sync twin from async source @stevenengland (old#542)
- refactor(oauth): generate sync twin from async source via unasync (#<!---->523) @stevenengland (old#541)
- refactor(two-factor): generate sync twin from async source via unasync (#<!---->522) @stevenengland (old#540)
- refactor(orders): generate sync twin from async source via unasync (#<!---->521) @stevenengland (old#539)
- refactor(order-modifications): generate sync twin from async source via unasync (#<!---->520) @stevenengland (old#538)
- refactor(portfolios): generate sync twin from async source via unasync @stevenengland (old#537)
- refactor(cost-report,tradeability): generate sync twins from async sources via unasync (#<!---->518) @stevenengland (old#536)
- refactor(account-transactions,transactions): generate sync twins from async sources via unasync @stevenengland (old#535)
- refactor(marketstate,exchange-mapping): generate sync twins from async sources via unasync (#<!---->516) @stevenengland (old#534)
- refactor(profile,health): generate sync twins from async sources via unasync @stevenengland (old#533)
- refactor(positions): generate sync twin from async source via unasync (#<!---->514) @stevenengland (old#532)
- build(unasync): async→sync twin generator + LoggingTransport tracer (#<!---->513) @stevenengland (old#531)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.5.1...0.5.2
## 0.5.1 - 2026-06-16
### 0.5.1
#### Bug Fixes
- fix(PRD): #<!---->443 cleanup — capstone findings @stevenengland (old#510)
#### Maintenance
<details>
<summary>8 changes</summary>
- refactor(auth): extract prepare_* helpers for the 2FA token-service @stevenengland (old#511)
- refactor(auth): extract 2FA decision helpers (#<!---->501) @stevenengland (old#508)
- refactor(auth): extract prepare_* helpers for OAuth bodies (#<!---->500) @stevenengland (old#507)
- refactor(resources): extract prepare_* helpers for order_modifications and positions @stevenengland (old#506)
- refactor(orders): extract prepare_* request helpers @stevenengland (old#505)
- refactor(resources): extract prepare_* helpers for three more resources (#<!---->497) @stevenengland (old#504)
- refactor(resources): extract prepare_* helpers for portfolios, marketstate, cost_report (#<!---->496) @stevenengland (old#503)
- refactor(resources): extract prepare_X request helpers (#<!---->495) @stevenengland (old#502)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.5.0...0.5.1
## 0.5.0 - 2026-06-03
### 0.5.0
#### Features
- feat(orders): account-scoped V2 order listing + CLI flag (#<!---->461) @stevenengland (old#490)
- test(tooling): enforce no private-module imports in tests @stevenengland (old#479)
- feat(client): soft-deprecate api_key, stop sending X-API-KEY @stevenengland (old#477)
- feat(exceptions): typed errors for two order-refusal message keys (#<!---->475) @stevenengland (old#476)
- fix(sandbox): OCO oco_sell_basic build_modification + tracer (#<!---->425) @stevenengland (old#431)
- feat(sandbox): wire bracket modify stage between place and cancel (#<!---->424) @stevenengland (old#430)
- feat(sandbox): bracket resting-SELL capture and complete <model>/<direction>/ rebaseline (#<!---->418) @stevenengland (old#420)
- feat(auth): 'auth use' takes credential alias via resolver (#<!---->401) @stevenengland (old#409)
- feat(auth): always-prompt alias with uniqueness gate and lazy legacy migration (#<!---->400) @stevenengland (old#408)
- feat(sandbox): spec-driven URL redaction for captured responses (#<!---->391) @stevenengland (old#398)
- feat(cli): echo env-sourced portfolio/account in order confirm prompt (#<!---->385) @stevenengland (old#394)
- feat(cli)!: unify the 7 deviant portfolio commands on --portfolio @stevenengland (old#393)
- feat(cli): SMARTBROKER_PORTFOLIO env support on --portfolio commands @stevenengland (old#392)
- feat(cli): shared options module + env support for --page-size, --account, --exchange @stevenengland (old#387)
- feat(cli): expose every server-side filter on orders list @stevenengland (old#375)
- feat(cli): add Number column to orders list table @stevenengland (old#367)
- feat(logging): -vvv enables httpx/httpcore DEBUG loggers @stevenengland (old#360)
- feat(auth): promote OAuth lifecycle events to INFO with redaction tests @stevenengland (old#359)
- feat(transport): retry attempts at WARNING (#<!---->302) @stevenengland (old#358)
- feat(logging): add per-call latency to HTTP heartbeat line @stevenengland (old#357)
- feat(logging): SBP_LOG env-var knob, CLI clamp, library-mode configure @stevenengland (old#356)
- feat(cli): exchange-mapping list command @stevenengland (old#354)
- feat(trading): exchange mapping SDK resource @stevenengland (old#353)
- feat(cli): add auth refresh command (#<!---->339) @stevenengland (old#348)
- feat(cli): auto-refresh expired bearer in 2FA resolver (#<!---->338) @stevenengland (old#347)
- feat(cli): autodetect JSON output when stdout is not a terminal @stevenengland (old#315)
- feat(cli): wire orders modification calculate+modify through render dispatch (#<!---->310) @stevenengland (old#314)
- feat(cli): wire orders realtime calculate+place through render dispatch (#<!---->309) @stevenengland (old#313)
- feat(cli): wire basic orders calculate + place through dispatch (#<!---->308) @stevenengland (old#312)
- feat(auth): log on 2FA mint entry; lift CLI -v to surface SDK INFO @stevenengland (old#295)
- feat(auth): add pre_approved_token_id and interactive knobs to 2FA cascade @stevenengland (old#292)
- test(sandbox): sandbox response-capture driver + shared mutating-client assembly @stevenengland (old#286)
- feat(sandbox): OCO + QUOTE mutating-tier verticals (#<!---->271) @stevenengland (old#276)
- feat(sandbox): STOP_LIMIT + TRAILING_STOP_LOSS order verticals (#<!---->270) @stevenengland (old#275)
- feat(sandbox): LIMIT + STOP_LOSS mutating verticals (#<!---->269) @stevenengland (old#274)
- feat(sandbox): mutating tier infra + MARKET tracer (#<!---->267) @stevenengland (old#272)
- feat(cli): migrate modifications to orders modification (#<!---->258) @stevenengland (old#259)
- feat(cli): S2 — orders realtime place command @stevenengland (old#256)
- feat(cli): S1 — orders place command with 2FA resolver and confirm helper @stevenengland (old#255)
- feat(cli): orders realtime calculate command @stevenengland (old#251)
- feat(trading): S4 — add OrderModel.QUOTE and RealtimeOrderRequest.model @stevenengland (old#250)
- feat(cli): add --trailing-stop, --trailing-stop-type, --validity-date-time to orders calculate @stevenengland (old#249)
- feat(cli): add --custody-country and --account-number to orders calculate @stevenengland (old#248)
- feat(trading): add OrderDirectionInput enum + migrate CLI --direction @stevenengland (old#247)
- feat(cli): gate 'auth use' behind require_any_account() @stevenengland (old#237)
- feat(cli): gate non-auth commands behind require_active_account() @stevenengland (old#236)
- feat(cli): self-healing 2FA status — refresh PENDING from token-service @stevenengland (old#230)
- feat(cli): interactive 2FA recovery in _run_with_retry @stevenengland (old#225)
- feat(sdk): cache-first TwoFactorTokenSource with guard callback (#<!---->211) @stevenengland (old#224)
- feat(auth): sbplus auth 2fa status and refresh CLI commands @stevenengland (old#223)
- feat(auth): 2FA 401 cascade with TwoFactorAuthFailedError @stevenengland (old#222)
#### Bug Fixes
- fix(orders): require stop_limit for STOP_MARKET orders @stevenengland (old#491)
- fix(PRD): #<!---->480 cleanup — capstone findings @stevenengland (old#489)
- fix(sandbox): STOP_LOSS stop_loss_sell_basic build_modification + tracer (#<!---->428) @stevenengland (old#433)
- fix(cli): pass credential through _reauth_oauth, harden resolver signature @stevenengland (old#438)
- fix(sandbox): OCO oco_sell_basic build_modification + tracer (#<!---->425) @stevenengland (old#431)
- fix(PRD): #<!---->416 cleanup — capstone findings @stevenengland (old#422)
- fix(sandbox): finish the MBG@<!---->GETTEX corpus rebaseline — clean LIMIT regeneration @stevenengland (old#415)
- fix(PRD): #<!---->397 cleanup — capstone findings @stevenengland (old#414)
- fix(sandbox): #<!---->390 capstone @stevenengland (old#406)
- fix(PRD): #<!---->380 cleanup — capstone findings @stevenengland (old#396)
- fix(orders): accept the total-less single-order response (#<!---->379) @stevenengland (old#381)
- fix(PRD): #<!---->368 cleanup — capstone findings @stevenengland (old#377)
- fix(orders): cancel by order number, modify by order id @stevenengland (old#364)
- fix(logging): post-merge cleanup for #<!---->299 @stevenengland (old#361)
- fix(PRD): #<!---->350 cleanup — capstone findings @stevenengland (old#355)
- fix(PRD): #<!---->337 cleanup — capstone findings @stevenengland (old#349)
- fix(PRD): #<!---->330 cleanup — capstone findings @stevenengland (old#346)
- fix(tools): tighten pytest-line filter and add basicConfig guard (#<!---->331) @stevenengland (old#340)
- fix(PRD): #<!---->320 cleanup — capstone findings @stevenengland (old#336)
- fix(PRD): #<!---->307 cleanup — capstone findings @stevenengland (old#316)
- fix(test/sandbox): cleanup_registry surface + MARKET-crypto skip (#<!---->284) @stevenengland (old#305)
- fix(sandbox): flip STOP_LOSS and TRAILING_STOP_LOSS descriptors to SELL @stevenengland (old#298)
- fix(sandbox): unblock OCO and route QUOTE through realtime @stevenengland (old#297)
- fix(PRD): #<!---->289 cleanup — capstone findings @stevenengland (old#294)
- fix(models): coerce CalculatedOrder.trailingStopType UNDEFINED sentinel to None @stevenengland (old#288)
- fix(sandbox): preserve nested two_factor when rewriting bearer entry @stevenengland (old#287)
- fix(PRD): #<!---->266 cleanup — capstone findings @stevenengland (old#277)
- fix(PRD): #<!---->215 cleanup — capstone findings @stevenengland (old#265)
- fix(PRD): #<!---->246 cleanup — capstone findings @stevenengland (old#262)
- fix(PRD): #<!---->245 cleanup — capstone findings @stevenengland (old#257)
- fix(PRD): #<!---->239 cleanup — capstone findings @stevenengland (old#254)
- fix(cli): PRD #<!---->232 cleanup — gate, stderr, two_factor property @stevenengland (old#238)
- fix(auth): guard eviction message and refreshed flag behind account check @stevenengland (old#231)
- fix(2fa): wire cache-first source and dedupe related scaffolding @stevenengland (old#227)
#### Documentation
- docs(README): document changes for portfolio identifier in CLI commands @stevenengland (old#395)
- docs(sandbox): retroactive READMEs for reachability + readonly tiers (#<!---->268) @stevenengland (old#273)
- docs: 2FA ADR, module map, glossary, and dev guide (#<!---->213) @stevenengland (old#226)
#### Maintenance
<details>
<summary>21 changes</summary>
- test(sandbox): tracer for MININVAMOUNT_EXCEEDS_BP error surface @stevenengland (old#488)
- test(sandbox): tracer for turbo-certificate tradeability (#<!---->483) @stevenengland (old#487)
- test(sandbox): settle V2 account-scoped order-list existence (#<!---->482) @stevenengland (old#486)
- test(sandbox): V2 portfolio-scoped order-list capture, probe & corpus guard (#<!---->481) @stevenengland (old#485)
- test(tooling): enforce no private-module imports in tests @stevenengland (old#479)
- test(sandbox): per-model bracketed-SELL tracer coverage on MBG@<!---->GETTEX (#<!---->419) @stevenengland (old#421)
- refactor(auth): rename account vocabulary to credential foundation (#<!---->399) @stevenengland (old#407)
- refactor(cli): rewire orders get to the dedicated endpoint (#<!---->369) @stevenengland (old#373)
- test(sandbox): cull low-value scaffolding tests (#<!---->334) @stevenengland (old#345)
- build(pre-commit): migrate mocking guards to sten-precommit-hooks v0.1.1 @stevenengland (old#344)
- test(conftest): add strict-log session guard (#<!---->332) @stevenengland (old#341)
- style: mockito-only guard + convert offenders (PRD #<!---->235) @stevenengland (old#329)
- test(sandbox): S3 — drive-model rewrite + exit codes + bounded retry @stevenengland (old#327)
- test(sandbox): S2 — convert stop-loss/stop-limit/oco/trailing descriptors to PriceIntent (#<!---->322) @stevenengland (old#326)
- test(sandbox): S1 — price-guard framework infra + LIMIT tracer (#<!---->321) @stevenengland (old#325)
- test(sandbox): #<!---->296 QUOTE realtime corpus capture (calc real, place GET-substituted) @stevenengland (old#319)
- refactor(setup.cfg): shrink per-file-ignores (#<!---->61) @stevenengland (old#306)
- refactor(sandbox): cut 2FA path over to TwoFactorTokenSource @stevenengland (old#293)
- test(sandbox): sandbox response-capture driver + shared mutating-client assembly @stevenengland (old#286)
- test(sandbox): readonly tests for orders calculate endpoints @stevenengland (old#264)
- test(orders): SDK unit coverage for Orders.calculate facade (#<!---->260) @stevenengland (old#263)
</details>
**Full Changelog**: https://github.com/stevenengland/smartbroker-plus-sdk/compare/0.4.0...0.5.0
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