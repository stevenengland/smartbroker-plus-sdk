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

<!-- TODO: Once the repository goes public, enable GitHub Private Vulnerability
Reporting under Settings → Security and replace the paragraph above with PVR
instructions. -->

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

- The `smartbroker_plus_api` SDK package published to PyPI

### Out of scope

- The upstream **Smartbroker+ vendor API** — report those issues to Smartbroker+ directly
- Unpatched vulnerabilities in **third-party dependencies** — open an issue or PR against the relevant upstream project
- The **CLI** shipped with this repository (not yet released)
