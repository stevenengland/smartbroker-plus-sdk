"""Resolve the vendor swagger specs that drive the corpus URL redaction.

Reads the ``[url_redaction]`` table of ``_redaction.toml``: required spec
files fail closed when absent, optional ones are skipped with a warning.
"""

from __future__ import annotations

import logging
import tomllib
from pathlib import Path
from typing import Mapping, Optional

_logger = logging.getLogger("sandbox.capture")


def load_url_spec_files(config_path: Path, repo_root: Path) -> list[Path]:
    """Resolve the repo-relative ``[url_redaction]`` spec files to absolute paths.

    The table classifies its specs explicitly: ``required_spec_files``
    are load-bearing for the corpus contract and fail closed when
    absent, while ``optional_spec_files`` cover an API being retired by
    the vendor and are skipped with a warning naming the missing file.

    The spec files are vendor material that is not distributed with this
    repository, so an absent required one is an un-hydrated checkout
    rather than a broken config and is reported as such.

    Args:
        config_path: Path to ``_redaction.toml``.
        repo_root: Repository root the entries are resolved against.

    Returns:
        Absolute paths of every spec file that is present, required
        specs first, in declaration order.

    Raises:
        ValueError: When the ``[url_redaction]`` table or its
            ``required_spec_files`` list is missing or malformed. URL
            redaction is load-bearing for the corpus contract, so
            silent degradation via a missing table is rejected at
            config load.
        FileNotFoundError: When a required spec file does not exist. The
            message names the missing path, the environment variable and
            the hydration script.
    """
    table = _read_url_redaction_table(config_path)
    required = _spec_entries(config_path, table, "required_spec_files")
    optional = _spec_entries(config_path, table, "optional_spec_files", default=[])
    resolved = [repo_root / entry for entry in required]
    for spec_file in resolved:
        if not spec_file.exists():
            raise FileNotFoundError(_absent_spec_message(spec_file))
    for entry in optional:
        spec_file = repo_root / entry
        if spec_file.exists():
            resolved.append(spec_file)
        else:
            _logger.warning("%s", _skipped_optional_spec_message(spec_file))
    return resolved


def _read_url_redaction_table(config_path: Path) -> dict[str, object]:
    """Read the ``[url_redaction]`` table, rejecting a config without one."""
    with open(config_path, "rb") as fh:
        data = tomllib.load(fh)
    table = data.get("url_redaction")
    if not isinstance(table, dict):
        raise ValueError(f"{config_path}: missing required [url_redaction] table")
    return table


def _spec_entries(
    config_path: Path,
    table: Mapping[str, object],
    key: str,
    *,
    default: Optional[list[str]] = None,
) -> list[str]:
    """Read one spec-file list from the table, or ``default`` when absent."""
    entries = table.get(key, default)
    if not isinstance(entries, list):
        raise ValueError(
            f"{config_path}: [url_redaction].{key} must be a list of paths"
        )
    return entries


def _skipped_optional_spec_message(spec_file: Path) -> str:
    """Build the notice for an optional vendor swagger spec that is absent."""
    return (
        f"optional vendor swagger spec not found, skipping: {spec_file}\n"
        "URL redaction continues with the specs that are present."
    )


def _absent_spec_message(spec_file: Path) -> str:
    """Build the actionable message for a missing vendor swagger spec."""
    return (
        f"vendor swagger spec not found: {spec_file}\n"
        "The vendor API documentation is not distributed with this "
        "repository. Hydrate it first:\n"
        "  SB_VENDOR_DOCS_REMOTE=<remote> ./tools/hydrate_vendor_docs.sh"
    )
