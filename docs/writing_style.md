# Writing style

The user-facing documents use a plain voice. The README and
[session lifetime](session_lifetime.md) show it at work.

## Voice

- Put one idea in each sentence.
- Use no em dashes and no en dashes.
- Use no semicolons in prose.
- Do not build a list from bold labels.
- Do not write "not X but Y". Say what the thing is.
- Use plain words.

An instruction aims at 20 words or fewer. A description aims at 25 or fewer.
These lengths guide the writer. No test measures them. Never bend a sentence
to meet them.

## Headings and terms

- Headings use sentence case. Proper nouns and identifiers keep their case.
- A heading that a test pins changes only together with that test.
- The decision records under `docs/decisions/` are never edited. A heading
  that one of them links to keeps its anchor.
- When the anchor of a heading changes, the same change updates every link to
  it. The link check fails otherwise.
- User documents say "public API". Bare "surface", "seam" and "load-bearing"
  become plain words. The contributor terms "public surface" and "public seam"
  stay in contributor documents.

## Keeping facts and meaning

- A rewrite keeps every fact, number and level of certainty.
- It keeps the meaning of every condition, order, precedence and limit. The
  nouns and numbers alone are not enough.
- It never changes code, commands, paths, identifiers, error messages or
  printed output.
- A comment in a fenced example that is prose is rewritten like prose.
- Strings that tests pin stay as they are.
- A pull request that rewrites a document lists its condition, order,
  precedence and limit statements. The reviewer compares them with the old
  text.

## Where a fact lives

A rewrite deletes only a true duplicate. It then links to the one home of the
fact.

Each kind of fact has a home:

- A code rule lives in the docstring of the module, class or method that owns
  it.
- A term lives in the [glossary](ubiquitous_language.md).
- A user task lives in its guide.
- Observed vendor behaviour lives in the
  [captured-responses record](api_official/captured_responses/README.md).

There are two exceptions. The `sbplus` skill files keep their own copy of
every fact, because agents install them outside the repository. They also gain
no link to a file outside `skills/sbplus/` that they do not link to already.
The README keeps a one-line summary with an absolute link, because PyPI shows
it outside the repository.

In the README, every link to a repository file is an absolute
`https://github.com/stevenengland/smartbroker-plus-sdk/blob/main/` URL.

## Diagrams

- A `text` tree or a Mermaid diagram goes only under `docs/`.
- Use one only where it explains a structure or a flow better than prose.
- It shows only facts the prose also states.
- The README has none, because PyPI shows Mermaid as raw text. The
  `skills/sbplus/` files have none either.

## Approved samples

The owner approved these samples. BEFORE is the old text.

### README note

```text
BEFORE  **1.0** — the public surface follows semantic versioning: breaking changes
        land only in a new major release. Upgrading from 0.x? See
        docs/upgrading_to_1_0.md. Unofficial project, not affiliated with Smartbroker+.

AFTER   **Version 1.0.** The public API follows semantic versioning. Breaking changes
        come only with a new major release. To upgrade from 0.x, read
        docs/upgrading_to_1_0.md. This is an unofficial project. It is not
        affiliated with Smartbroker+.
```

### README features

```text
BEFORE  - **OAuth2 Authorization Code + PKCE helpers** — full RFC 7636 implementation;
          the SDK handles token exchange, refresh, and revocation.
        - **Session lifetime tracking** — records when the 30-day login session ends,
          exposes it as `refresh_expires_at`, and warns in its last seven days.
        - **Sync and async parity** — `SmartbrokerClient` and `AsyncSmartbrokerClient`
          expose identical resource surfaces.

AFTER   - OAuth2 login with the Authorization Code and PKCE flow. The SDK implements
          RFC 7636 in full. It exchanges the code, refreshes the token and revokes it.
        - The SDK records when the 30-day login session ends and gives you that time
          as `refresh_expires_at`. It warns you during the last seven days.
        - `SmartbrokerClient` and `AsyncSmartbrokerClient` have the same resources
          and the same methods.
```

### README quick start

```text
BEFORE  Your application owns the browser half of the OAuth flow: it registers the
        redirect URI with the authorization server and serves it, it checks that the
        callback answers the request it sent, and it decides where the issued session
        is kept. The SDK owns the half that follows — exchanging the authorization
        code, refreshing the access token, and signing every request.

AFTER   Your application does the browser part of the OAuth flow:
        - It registers the redirect URI with the authorization server and serves it.
        - It checks that the callback answers the request it sent.
        - It decides where to keep the issued session.
        The SDK does the rest. It exchanges the authorization code, refreshes the
        access token and signs every request.
```

### Architecture cell

```text
BEFORE  | `_cli/_seal.py` | `Seal`: the construction proof of the guarded values
        (`CheckedTarget`, `CredentialRead`, `TokenSnapshot`, `PreparedCredential`,
        `LoginDestination`, `TokenCommit`). Each of their modules holds one private
        seal, passes it as the `proof` init-only field from its producers, and refuses
        any other proof in `__post_init__`, so `dataclasses.replace` or
        `type(value)(...)` builds none; a seal made elsewhere is a different object. |

AFTER   | `_cli/_seal.py` | `Seal` proves that a guarded value was built by its own
        module. Any other construction raises `TypeError`. |
```

## Method and origin

The rules come from the
[ste80-humanizer](https://github.com/Dodaios/ste80-humanizer) in its Humanize
mode. It first removes the signs of machine writing. It then applies
simplified technical English at a moderate level.

Nothing from that project is copied into this repository, installed or run.
No style checker runs, and there are no disable comments. Review holds the
voice.
