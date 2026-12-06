# Security policy

## Reporting a vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

This repository is currently private. Until it becomes public and GitHub's
[Private Vulnerability Reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability)
(PVR) is enabled, report security vulnerabilities to the maintainer directly.
Contact them through their GitHub profile:
**[@stevenengland](https://github.com/stevenengland)**.

Include as much detail as you can:

- A description of the vulnerability and its potential impact
- Steps to reproduce, or a minimal proof of concept
- Affected versions, if known

Leave the following **out** of any report. A reproduction never needs them:

- credentials and client secrets
- OAuth and 2FA tokens
- account numbers of every spelling: account number, custody account number,
  customer number and counterparty account number
- IBANs
- account holder and portfolio names
- portfolio ids
- account, customer, profile and device ids
- free-text booking fields
- unsanitized request or response bodies

Verbose CLI output (`-vv`, `-vvv`, `SBP_LOG=debug|trace`) contains full
request and response bodies with no field-level redaction. No filter makes it
safe to share, so leave it out. If the report needs a response body, run the
command with `-o json`. Pipe the output through
[`skills/sbplus/redact.py`](skills/sbplus/redact.py), and read the result
before you share it. A report without the sensitive parts is easier to act
on.

## Before this repository goes public

The reporting instructions above are accurate while the repository is
private. Publication makes them wrong, so it comes with this checklist:

1. Enable **Private Vulnerability Reporting** under Settings → Advanced
   Security. Then confirm that the **Security** tab of the repository offers
   **Report a vulnerability**.
2. Replace the paragraph under
   [Reporting a vulnerability](#reporting-a-vulnerability) that begins "This
   repository is currently private". Use this text, verbatim:

   > Report security vulnerabilities through GitHub's
   > [Private Vulnerability Reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability)
   > (PVR). Open the **Security** tab of the repository, choose **Report a
   > vulnerability**, and complete the advisory form. The report stays
   > private to you and the maintainers until an advisory is published.

3. Delete this section.

Step 1 comes before step 2. The replacement text names a channel that does
not exist until PVR is enabled.

## Response window

| Stage | Target |
|---|---|
| Initial acknowledgement | Within **5 business days** of receipt |
| Coordinated disclosure | Agreed with the reporter. The default is **90 days**. |

## Scope

### In scope

- The `smartbroker_plus_sdk` SDK package published to PyPI
- The `sbplus` **CLI** shipped with this repository, including the agent skill
  under `skills/sbplus/`

### Out of scope

- The upstream **Smartbroker+ vendor API**. Report those issues to
  Smartbroker+ directly.
- Unpatched vulnerabilities in **third-party dependencies**. Open an issue or
  PR against the upstream project concerned.
