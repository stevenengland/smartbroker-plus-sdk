"""Pure URL-substring redactor driven by vendor OpenAPI path templates.

Loads ``paths:`` entries from one or more swagger YAML spec files,
compiles each as a suffix-anchored regex with named capture groups per
``{paramName}`` segment, and rewrites every matching string scalar in a
parsed JSON payload so each captured segment becomes an uppercase
snake-case placeholder (``{portfolioId}`` -> ``<PORTFOLIO_ID>``).

Pairs with :mod:`tests.sandbox._response_redactor`: both expose a
pure-function entry point that returns a new structure and mutates
neither argument.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import yaml

from ._response_redactor import JsonValue

_PARAM_SEGMENT = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")


@dataclass(frozen=True)
class CompiledTemplate:
    """A swagger path template compiled to a suffix-anchored regex.

    Attributes:
        pattern: The compiled regex; matches anywhere a URL string ends
            with the path template (any prefix tolerated, optional
            trailing slash).
        placeholders: Mapping of named capture group to its placeholder
            substitution (e.g. ``"portfolioId" -> "<PORTFOLIO_ID>"``).
    """

    pattern: re.Pattern[str]
    placeholders: dict[str, str]


def load_url_templates(spec_files: Sequence[Path]) -> list[CompiledTemplate]:
    """Parse swagger spec files and compile every ``paths:`` entry.

    Args:
        spec_files: Spec files to read, in order.

    Returns:
        Compiled templates, one per ``paths:`` declaration across the
        spec files, in declaration order.

    Raises:
        FileNotFoundError: When a spec file does not exist; the message
            names the offending file.
        ValueError: When a spec file is unparseable or lacks a
            ``paths:`` mapping; the message names the offending file.
    """
    compiled: list[CompiledTemplate] = []
    for spec_file in spec_files:
        compiled.extend(_load_one(spec_file))
    return compiled


def redact_urls(payload: JsonValue, templates: Sequence[CompiledTemplate]) -> JsonValue:
    """Recursively rewrite URL substrings in string scalars.

    For each string scalar in ``payload`` and each compiled template,
    matching path-parameter segments are substituted with their
    placeholder. Non-string scalars are returned as-is; dicts and lists
    are reconstructed without mutating the input.

    Args:
        payload: Parsed JSON value to scan.
        templates: Compiled URL templates to apply.

    Returns:
        New structure with URL substrings rewritten; input not mutated.
    """
    if isinstance(payload, dict):
        return {key: redact_urls(value, templates) for key, value in payload.items()}
    if isinstance(payload, list):
        return [redact_urls(item, templates) for item in payload]
    if isinstance(payload, str):
        return _rewrite_string(payload, templates)
    return payload


def _rewrite_string(value: str, templates: Sequence[CompiledTemplate]) -> str:
    for template in templates:
        match = template.pattern.search(value)
        if match is None:
            continue
        rewritten = value
        for group, placeholder in template.placeholders.items():
            captured = match.group(group)
            rewritten = rewritten.replace(captured, placeholder, 1)
        value = rewritten
    return value


def _load_one(spec_file: Path) -> list[CompiledTemplate]:
    if not spec_file.exists():
        raise FileNotFoundError(f"spec file not found: {spec_file}")
    paths = _read_paths(spec_file)
    return [_compile_template(template) for template in paths]


def _read_paths(spec_file: Path) -> dict[str, object]:
    try:
        data = yaml.safe_load(spec_file.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"unparseable spec file: {spec_file}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"spec file is not a mapping: {spec_file}")
    paths = data.get("paths")
    if not isinstance(paths, dict):
        raise ValueError(f"spec file lacks 'paths' mapping: {spec_file}")
    return paths


def _compile_template(template: str) -> CompiledTemplate:
    placeholders: dict[str, str] = {}
    pieces: list[str] = []
    cursor = 0
    for match in _PARAM_SEGMENT.finditer(template):
        pieces.append(re.escape(template[cursor : match.start()]))
        param_name = match.group(1)
        pieces.append(f"(?P<{param_name}>[^/]+)")
        placeholders[param_name] = _placeholder_for(param_name)
        cursor = match.end()
    pieces.append(re.escape(template[cursor:]))
    body = "".join(pieces)
    pattern = re.compile(rf".*?{body}/?$")
    return CompiledTemplate(pattern=pattern, placeholders=placeholders)


def _placeholder_for(param_name: str) -> str:
    snake = _CAMEL_BOUNDARY.sub(r"\1_\2", param_name)
    return f"<{snake.upper()}>"
