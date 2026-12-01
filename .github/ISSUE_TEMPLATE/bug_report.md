---
name: Bug report
about: Something is not working as it should
title: ""
labels: ""
assignees: ""
---

**Describe the bug**
A clear and concise description of what the bug is.

**To Reproduce**
Steps to reproduce the behavior:

1. Go to '...'
2. Click on '...'
3. Scroll down to '....'
4. See error

**Expected behavior**
A clear and concise description of what you expected to happen.

> [!WARNING]
> **Redact before you paste.** An issue is public and permanent. Remove
> credentials and client secrets, OAuth and 2FA tokens, account numbers of
> every spelling (account number, custody account number, customer number,
> counterparty account number), IBANs, account holder and portfolio names,
> portfolio ids, account/customer/profile/device ids, free-text booking
> fields, and unsanitized request or response bodies.
>
> Verbose CLI output is the biggest risk: `-vv`, `-vvv` and
> `SBP_LOG=debug|trace` dump full request and response bodies with **no**
> field-level redaction, and no filter makes them safe to share — leave them
> out. If a response body matters, run the command with `-o json`, pipe the
> output through [`skills/sbplus/redact.py`](../../skills/sbplus/redact.py),
> and read the result before attaching it.

**Screenshots & Logfiles**
If applicable, add screenshots and logfiles to help explain your problem.

**Versions:**

- Python version: <!-- determine this with `python --version` on the console -->
- Operating system:

**Additional context**
Add any other context about the problem here.
