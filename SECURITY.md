# Security Policy

## Reporting a Vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

This repository is currently private. Until it becomes public and GitHub's
[Private Vulnerability Reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability)
(PVR) is enabled, please report security vulnerabilities by contacting the
maintainer directly via their GitHub profile: **[@stevenengland](https://github.com/stevenengland)**.

Include as much detail as possible:

- A description of the vulnerability and its potential impact
- Steps to reproduce or a minimal proof-of-concept
- Affected versions (if known)

Leave the following **out** of any report — a reproduction never needs them:
credentials and client secrets, OAuth and 2FA tokens, account numbers of every
spelling (account number, custody account number, customer number,
counterparty account number), IBANs, account holder and portfolio names,
portfolio ids, account/customer/profile/device ids, free-text booking fields,
and unsanitized request or response bodies. Verbose CLI output (`-vv`, `-vvv`,
`SBP_LOG=debug|trace`) contains full request and response bodies with no
field-level redaction, and no filter makes it safe to share: leave it out. If
the report needs a response body, run the command with `-o json`, pipe the
output through [`skills/sbplus/redact.py`](skills/sbplus/redact.py), and read
the result before sharing it. A report with the sensitive parts removed is
easier to act on, not harder.

## Before This Repository Goes Public

The reporting instructions above are accurate while the repository is private.
Publication invalidates them, so it carries this checklist:

1. Enable **Private Vulnerability Reporting** under Settings → Advanced
   Security, and confirm that the repository's **Security** tab then offers
   **Report a vulnerability**.
2. Replace the paragraph under
   [Reporting a Vulnerability](#reporting-a-vulnerability) that begins "This
   repository is currently private" with this text, verbatim:

   > Please report security vulnerabilities through GitHub's
   > [Private Vulnerability Reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability)
   > (PVR): open the repository's **Security** tab, choose **Report a
   > vulnerability**, and complete the advisory form. The report stays private
   > to you and the maintainers until an advisory is published.

3. Delete this section.

Step 1 comes before step 2: the replacement text names a channel that does not
exist until PVR is enabled.

## Response Window

| Stage | Target |
|---|---|
| Initial acknowledgement | Within **5 business days** of receipt |
| Coordinated disclosure | Agreed with the reporter; default **90 days** |

## Supported Versions

The project has not yet reached a stable `1.0` release. Until then, only the
`main` branch receives security fixes. Pre-release versions on other branches
are not supported.

| Version | Supported |
|---|---|
| `main` (pre-release) | ✅ |
| All other branches | ❌ |

## Scope

### In scope

- The `smartbroker_plus_sdk` SDK package published to PyPI
- The `sbplus` **CLI** shipped with this repository, including the agent skill
  under `skills/sbplus/`

### Out of scope

- The upstream **Smartbroker+ vendor API** — report those issues to Smartbroker+ directly
- Unpatched vulnerabilities in **third-party dependencies** — open an issue or PR against the relevant upstream project
