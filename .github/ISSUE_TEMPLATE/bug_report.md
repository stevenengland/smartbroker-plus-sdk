---
name: Bug report
about: Something is not working as it should
title: ""
labels: ""
assignees: ""
---

## Describe the bug

Describe clearly and briefly what the bug is.

## To reproduce

Steps to reproduce the behavior:

1. Go to '...'
2. Click on '...'
3. Scroll down to '....'
4. See error

## Expected behavior

Describe clearly and briefly what you expected to happen.

> [!WARNING]
> **Redact before you paste.** An issue is public and permanent. Remove these:
>
> - credentials and client secrets
> - OAuth and 2FA tokens
> - account numbers of every spelling: account number, custody account
>   number, customer number and counterparty account number
> - IBANs
> - account holder and portfolio names
> - portfolio ids
> - account, customer, profile and device ids
> - free-text booking fields
> - unsanitized request or response bodies
>
> Verbose CLI output is the biggest risk. `-vv`, `-vvv` and
> `SBP_LOG=debug|trace` dump full request and response bodies with **no**
> field-level redaction. No filter makes them safe to share, so leave them
> out. If a response body matters, run the command with `-o json`. Pipe the
> output through [`skills/sbplus/redact.py`](../../skills/sbplus/redact.py),
> and read the result before you attach it.

## Screenshots and log files

If they help explain your problem, add screenshots and log files.

## Versions

- Python version: <!-- Run `python --version` in a terminal to find it. -->
- Operating system:

## Additional context

Add any other context about the problem here.
