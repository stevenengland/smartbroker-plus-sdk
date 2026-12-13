"""Architecture invariant: the workspace VS Code settings are not tracked.

``.vscode/settings.json`` carries a terminal auto-approve allowlist. Shipped in
the repository it would let text written by outsiders reach a shell, so each
clone keeps its own copy locally.
"""

from tests.architecture._tracked_files import tracked_files


def test_workspace_vscode_settings_are_not_tracked() -> None:
    assert tracked_files(".vscode/settings.json") == []
