"""Redact raw capture responses and write them into the response corpus.

Each writer reads the recorder's raw directory, runs the matching files
through field redaction then URL redaction, and writes them under
``docs/api_official/captured_responses/``, laid out by order model and
direction or by surface family.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, Optional, Sequence

from ._response_redactor import load_redaction_config, redact
from ._url_redactor import CompiledTemplate, load_url_templates, redact_urls
from ._url_spec import load_url_spec_files

_ENDPOINT_STEM_MARKERS: tuple[tuple[str, str], ...] = (
    ("orders_calculate_basic", "POST_calculate"),
    ("orders_calculate_realtime", "POST_calculate"),
    ("orders_create_basic", "POST_place"),
    ("orders_create_realtime", "POST_place"),
    ("modification-properties", "GET_modification-properties"),
    ("modification-history", "GET_modification-history"),
    ("calculate-modification", "POST_calculate_modification"),
    ("_modify.json", "POST_modify"),
)


def _classify_endpoint(raw_filename: str) -> Optional[str]:
    """Map a recorder filename to a clean ``<METHOD>_<endpoint>`` stem.

    Recorder filenames look like
    ``POST_b2b_api_v1_portfolios_<id>_orders_calculate_basic.json``. Only
    the three order-flow endpoints belong in the corpus; everything else
    (portfolio listings and other surfaces) is skipped. Token and logout
    responses never reach the raw directory: the recorder does not write
    them.

    Args:
        raw_filename: The recorder-produced filename.

    Returns:
        The corpus file stem, or ``None`` when the file is not part of
        the order-flow corpus.
    """
    for marker, stem in _ENDPOINT_STEM_MARKERS:
        if marker in raw_filename:
            return stem
    return None


def write_redacted_corpus(
    raw_dir: Path,
    model: str,
    direction: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> list[Path]:
    """Write redacted order-flow responses from ``raw_dir`` into the corpus.

    Each ``*.json`` file in ``raw_dir`` is classified; order-flow files
    are parsed, run through field redaction then URL redaction, and
    written to ``corpus_root / model / direction / <stem>.json``.
    Non-order-flow files are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        model: Order-model corpus directory name (e.g. ``"market"``).
        direction: Order-direction sub-path (``"buy"`` or ``"sell"``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates from
            :func:`tests.sandbox._url_redactor.load_url_templates`. Pass
            an explicit empty sequence to skip URL redaction.

    Returns:
        The list of corpus file paths written, in directory-listing order.
    """
    written: list[Path] = []
    model_dir = corpus_root / model / direction
    for raw_file in sorted(raw_dir.glob("*.json")):
        stem = _classify_endpoint(raw_file.name)
        if stem is None:
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        model_dir.mkdir(parents=True, exist_ok=True)
        dest = model_dir / f"{stem}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        written.append(dest)
    return written


# Surface-family top-level corpus directory for the V2 order-list captures
# (PRD old#480 D3 — non-order-model surfaces are laid out as their own family
# directory, by analogy with the ``<model>/<direction>/`` order-flow rule).
_ORDERS_V2_FAMILY = "orders_v2"

# Recorder-filename marker for the V2 portfolio-scoped order-list GET. The
# recorder keys files by ``{METHOD}_{path}.json``; the V2 list path is
# ``/b2b/api/v2/portfolios/{id}/orders/{scope}`` so its raw filename contains
# ``b2b_api_v2_portfolios`` and ends in ``_orders_{scope}.json``.
_V2_LIST_PATH_MARKER = "b2b_api_v2_portfolios"

# Surface-family top-level corpus directory for the turbo-certificate
# tradeability capture (PRD old#480 — non-order-model surfaces laid out as
# their own family directory). The turbo sub-segment plays the
# ``<direction>`` role by analogy with the order-flow rule.
_TRADEABILITY_FAMILY = "tradeability"
_TRADEABILITY_TURBO_SEGMENT = "turbo"

# Recorder-filename marker for the V2 portfolio-scoped tradeability GET. The
# path is ``/b2b/api/v2/portfolios/{id}/tradeability/{isin}`` so its raw
# filename contains both ``b2b_api_v2_portfolios`` and ``tradeability``.
_TRADEABILITY_PATH_MARKER = "tradeability"

# Surface-family top-level corpus directory for captured RFC 9457 error
# bodies (PRD old#480 — error bodies get their own ``errors/`` family so they
# never collide with a model's success ``POST_calculate.json``). The
# ``<messageKey>`` plays the per-surface filename role.
_ERRORS_FAMILY = "errors"


def _error_message_key(payload: object) -> Optional[str]:
    """Return the vendor ``messageKey`` from an RFC 9457 body, else ``None``.

    The recorder writes every response body verbatim, including error
    bodies (observed reality). An RFC 9457 problem detail carries the
    vendor-specific key at ``properties.messageKey``.

    Args:
        payload: A parsed recorder response body.

    Returns:
        The ``messageKey`` string when the body is a problem detail that
        carries one, else ``None`` (a success body or any other shape).
    """
    if not isinstance(payload, dict):
        return None
    properties = payload.get("properties")
    if not isinstance(properties, dict):
        return None
    message_key = properties.get("messageKey")
    return message_key if isinstance(message_key, str) else None


def write_error_corpus(
    raw_dir: Path,
    message_key: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured error body for ``message_key`` and write it.

    Scans ``raw_dir`` for a recorder response whose RFC 9457
    ``properties.messageKey`` equals ``message_key`` — matching on the
    body, not the filename, so any endpoint that surfaced the error
    qualifies. The first match is run through field redaction then URL
    redaction (notably scrubbing the ``instance`` URL) and written to
    ``corpus_root / errors / <message_key>.json``. Non-matching files
    (success bodies) are skipped; the recorder never writes token or
    logout responses into ``raw_dir``.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        message_key: Vendor ``messageKey`` to capture (e.g.
            ``"MININVAMOUNT_EXCEEDS_BP"``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        error body carrying ``message_key``.
    """
    dest_dir = corpus_root / _ERRORS_FAMILY
    for raw_file in sorted(raw_dir.glob("*.json")):
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        if _error_message_key(payload) != message_key:
            continue
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{message_key}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def _is_v2_list_file(raw_filename: str, scope: str) -> bool:
    """Return True when ``raw_filename`` is the V2 list GET for ``scope``.

    Args:
        raw_filename: Recorder-produced filename.
        scope: The order-state scope segment (``open``/``executed``/``all``).

    Returns:
        True when the file is the V2 portfolio-scoped list response for
        the given scope, else False.
    """
    return (
        raw_filename.startswith("GET_")
        and _V2_LIST_PATH_MARKER in raw_filename
        and raw_filename.endswith(f"_orders_{scope}.json")
    )


def write_readonly_v2_list_corpus(
    raw_dir: Path,
    scope: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured V2 list response and write it into the corpus.

    The single V2-list GET response in ``raw_dir`` is parsed, run through
    field redaction then URL redaction, and written to
    ``corpus_root / orders_v2 / <scope> / GET_orders_<scope>.json``.
    Non-matching files (other surfaces) are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        scope: The order-state scope segment (``open``/``executed``/``all``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        V2-list response for ``scope``.
    """
    dest_dir = corpus_root / _ORDERS_V2_FAMILY / scope
    for raw_file in sorted(raw_dir.glob("*.json")):
        if not _is_v2_list_file(raw_file.name, scope):
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"GET_orders_{scope}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def _is_tradeability_file(raw_filename: str) -> bool:
    """Return True when ``raw_filename`` is the V2 tradeability-check GET.

    Args:
        raw_filename: Recorder-produced filename.

    Returns:
        True when the file is a V2 portfolio-scoped tradeability response,
        else False (other surfaces are skipped).
    """
    return (
        raw_filename.startswith("GET_")
        and _V2_LIST_PATH_MARKER in raw_filename
        and _TRADEABILITY_PATH_MARKER in raw_filename
    )


def write_readonly_tradeability_turbo_corpus(
    raw_dir: Path,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured turbo tradeability response and write it to the corpus.

    The single tradeability-check GET response in ``raw_dir`` is parsed, run
    through field redaction then URL redaction, and written to
    ``corpus_root / tradeability / turbo / GET_tradeability_check.json``.
    Non-matching files (other surfaces) are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        tradeability response.
    """
    dest_dir = corpus_root / _TRADEABILITY_FAMILY / _TRADEABILITY_TURBO_SEGMENT
    for raw_file in sorted(raw_dir.glob("*.json")):
        if not _is_tradeability_file(raw_file.name):
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / "GET_tradeability_check.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def corpus_writing_context(
    config_path: Path,
    repo_root: Path,
) -> tuple[Path, dict[str, str], list[CompiledTemplate]]:
    """Resolve the corpus root, redaction config and URL templates.

    Shared by the mutating driver and the readonly-capture seam so both
    write through the same redaction contract.

    Args:
        config_path: Path to ``_redaction.toml``.
        repo_root: Repository root used to resolve URL-spec files.

    Returns:
        ``(corpus_root, config, url_templates)``.
    """
    corpus_root = repo_root / "docs" / "api_official" / "captured_responses"
    config = load_redaction_config(config_path)
    url_templates = load_url_templates(load_url_spec_files(config_path, repo_root))
    return corpus_root, config, url_templates


_CorporaSummary = tuple[list[Path], dict[str, list[str]]]


def write_redacted_corpora(
    raw_dirs: Mapping[tuple[str, str], str],
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> _CorporaSummary:
    """Fan out per-``(model, direction)`` raw dirs through the corpus writer."""
    written: list[Path] = []
    captured: dict[str, list[str]] = {}
    for (model, direction), raw_dir in raw_dirs.items():
        paths = write_redacted_corpus(
            Path(raw_dir),
            model,
            direction,
            corpus_root,
            config,
            url_templates,
        )
        written.extend(paths)
        captured[f"{model}/{direction}"] = [path.stem for path in paths]
    return written, captured
