"""The repository's GitHub workflows as their tests read them.

Tests that walk every workflow, or open one by name, go through this module,
so a change to where workflows live or how they are parsed is one edit.
"""

from pathlib import Path
from typing import Any, Dict, Iterator, Tuple

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"

Workflow = Dict[str, Any]


def load_workflow(path: Path) -> Workflow:
    """Parse the workflow file at ``path``."""
    loaded: Workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def all_workflows() -> Iterator[Tuple[str, Workflow]]:
    """Yield the file name and parsed content of every workflow, sorted by name."""
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        yield path.name, load_workflow(path)
