# detect-secrets for Credential Scanning

**Issue:** #633
**Status:** Implemented

---

## Context

Nothing in the commit path looked at content for credentials. The eight
pre-commit hooks cover formatting, sync/async parity, lint, types and
project conventions; `code_security.yml` covers vulnerable dependencies
and malicious packages. The `.gitignore` rules for `.env*` and
`data/secrets/*.json` protect files whose *name* gives them away, which is
why a `CLIENT_SECRET="…"` assignment inside an ordinary shell script
(#632) survived 212 commits: no filename rule was ever going to catch it.

The repository also carries strings that *look* like credentials and are
not: the published RFC 7636 Appendix B PKCE verifier and challenge in
`tests/auth/test_oauth_pkce.py`, dummy ISINs and account numbers of the
`DE0001234567` shape, and roughly forty placeholder client-secret and
api-key fixtures. A scanner that cannot record those as known-benign is a
scanner that gets switched off within a week.

## Decision

Adopt **detect-secrets** (Yelp) with a committed `.secrets.baseline`,
running in two places:

- **Pre-commit**, first in the hook order — a rejected commit fails
  before the slow type checkers run.
- **`code_security.yml`**, over `git ls-files`, sharing the same
  baseline. The hook is local and advisory — `--no-verify` skips it, and
  a clone that never installed the hooks never runs it. The workflow runs
  on the pull request regardless, which is what makes the check hard to
  avoid by accident.

Being hard to avoid by accident is not the same as being mandatory, and
the workflow is deliberately the weaker of the two claims: it is not a
required status check (branch protection on `main` requires
`check_and_coverage` alone), and it is skipped entirely for a pull
request whose title contains `[skip ci]`. Promoting it to a required
check was considered and declined — the scan stays a reporting security
job alongside `guarddog` and `pip-audit` rather than a merge gate.

The version is named once, in the hook `rev:`; the workflow reads it out
of `.pre-commit-config.yaml` at install time. A different version means a
different plugin set, and the baseline is keyed to it, so the two copies
cannot be allowed to drift — and the cheapest way to guarantee that is
to have only one of them.

**gitleaks was the alternative** and lost on fit rather than merit. Its
pre-commit hook is `language: golang` and there is no Go toolchain in the
dev container; its allowlisting is regex-and-path based, which for this
repository would mean either a rule per fixture or a blanket
`tests/`-wide exemption. detect-secrets installs from PyPI like every
other tool here, and its baseline records the *hash of a specific string
at a specific line*, so a fixture stays allowlisted while a real
credential appearing next to it still trips the hook.

**Every one of the 54 baseline entries is audited `is_secret: false`.**
The baseline is an allowlist of verified false positives, not a snapshot
of "whatever the tool found on the day".

## Consequences

- Adding a fixture that trips a plugin means either an inline
  `# pragma: allowlist secret` comment or a baseline update — both are
  visible in review, which is the point.
- The baseline records line numbers. Edits that move a flagged line
  produce a baseline diff; `detect-secrets scan --baseline
  .secrets.baseline` re-anchors it without re-auditing.
- Both copies see only the working tree. A credential added in one commit
  and removed in a later one — the shape of #632, and the shape of any
  "oops, fixed it" force-push — passes both, because by the time either
  runs it is no longer in any file. Closing that would mean scanning the
  commit range on every pull request; instead the history is scanned by
  hand at the moments it matters, and the recipe is written down in
  [`docs/development.md`](../development.md#scanning-the-whole-history).
- A full-history scan over every blob in the pack (2 831 blobs, 1 122
  commits at adoption) found exactly one real credential — the one #632
  tracks — plus the RFC test vectors and the dummy fixtures. It confirms
  the earlier manual entropy sweep; it does not remove anything, and
  purging the pack remains #632's job.
- Neither copy is push protection. GitHub secret scanning with push
  protection is free for public repositories and should be enabled with
  the visibility flip; until then the workflow is the stand-in, with the
  limits noted above.
