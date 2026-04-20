# Changelog

## [Unreleased]

### Added

- **CLI** (`smartbroker` command): full OAuth2 PKCE browser login flow, token cache
  (`~/.cache/smartbroker/`), multi-account support, and `auth login / logout / status / use / list`
  subcommands.
- **CLI** output formats for all data commands: `table` (default), `wide`, `detail`, `json`
  (via `-o` / `--output` or `SMARTBROKER_OUTPUT` env var).
- **CLI** `orders list / get`, `portfolios list`, `positions list`, `transactions list`,
  `tradeability check`, `modifications list`, `cost-report estimate` commands.
- **Token refresh persistence**: refreshed tokens are automatically written back to the cache
  after every command via the error-handler `finally` block.
- **Security**: OAuth callback server validates that the redirect URI host is a loopback address
  (`127.0.0.1`, `localhost`, `::1`) before binding.

### Fixed

- `FileTokenCache` now enforces `0700` permissions on pre-existing cache directories.
- `orders get` now paginates through all pages so orders beyond the first page are no longer
  silently missed.
- `--timeout` global option is now correctly wired to the underlying `httpx.Client`.
- `auth logout` now calls the server-side revocation endpoint before clearing the local cache.
- `cost-report estimate --output detail` no longer duplicates the full report once per cost row.

