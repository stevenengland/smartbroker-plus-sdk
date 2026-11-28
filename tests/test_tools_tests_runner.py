from __future__ import annotations

from importlib import util as importlib_util
import os
from pathlib import Path
import subprocess
from types import ModuleType
from typing import Iterator

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
E2E_TARGET = "tests/e2e/test_account_transactions_cli.py"
SANDBOX_TARGET = "tests/sandbox/reachability/test_harness_smoke.py"


def _load_tests_runner() -> ModuleType:
    module_path = REPO_ROOT / "tools" / "tests.py"
    spec = importlib_util.spec_from_file_location("_tools_tests_runner", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tests_runner = _load_tests_runner()


@pytest.fixture(autouse=True)
def _clear_e2e_env() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    prior = os.environ.pop("E2E_COLLECT", None)
    try:
        yield
    finally:
        os.environ.pop("E2E_COLLECT", None)
        if prior is not None:
            os.environ["E2E_COLLECT"] = prior


@pytest.fixture(autouse=True)
def _clear_sandbox_env() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    prior = os.environ.pop("SANDBOX_COLLECT", None)
    try:
        yield
    finally:
        os.environ.pop("SANDBOX_COLLECT", None)
        if prior is not None:
            os.environ["SANDBOX_COLLECT"] = prior


@pytest.fixture(autouse=True)
def _clear_artifact_env() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    prior = os.environ.pop("ARTIFACT_COLLECT", None)
    try:
        yield
    finally:
        os.environ.pop("ARTIFACT_COLLECT", None)
        if prior is not None:
            os.environ["ARTIFACT_COLLECT"] = prior


@pytest.mark.parametrize(
    "argv,expected_extra,expected_env,expected_argv",
    [
        pytest.param(
            [],
            ["-m", "not e2e"],
            None,
            [],
            id="default-excludes-e2e",
        ),
        pytest.param(
            ["--no-cov"],
            ["-m", "not e2e", "--no-cov"],
            None,
            [],
            id="default-with-no-cov-appends-flag",
        ),
        pytest.param(
            ["--e2e"],
            ["-m", "e2e", "--no-cov"],
            "1",
            [],
            id="e2e-flag-selects-e2e-and-disables-coverage",
        ),
        pytest.param(
            ["--all"],
            ["-m", "e2e or not e2e"],
            "1",
            [],
            id="all-flag-selects-everything-with-coverage",
        ),
        pytest.param(
            ["--all", "--no-cov"],
            ["-m", "e2e or not e2e", "--no-cov"],
            "1",
            [],
            id="all-flag-with-no-cov-disables-coverage",
        ),
    ],
)
def test_build_marker_args(argv, expected_extra, expected_env, expected_argv):
    extra = tests_runner._build_marker_args(argv)

    assert extra == expected_extra
    assert argv == expected_argv
    if expected_env is None:
        assert "E2E_COLLECT" not in os.environ
    else:
        assert os.environ.get("E2E_COLLECT") == expected_env


def test_all_and_e2e_are_mutually_exclusive():
    with pytest.raises(SystemExit) as exc_info:
        tests_runner._build_marker_args(["--all", "--e2e"])

    assert exc_info.value.code == 2


@pytest.mark.parametrize(
    "arg,expected",
    [
        ("tests/unit/test_foo.py", True),
        ("tests/e2e/test_foo.py::TestX::test_y", True),
        ("src/foo.py", True),
        ("some/path", True),
        ("-k", False),
        ("pagination", False),
        ("--short", False),
        ("", False),
    ],
)
def test_looks_like_target(arg, expected):
    assert tests_runner._looks_like_target(arg) is expected


@pytest.mark.parametrize(
    "argv,expected",
    [
        ([], False),
        (["-k", "pagination"], False),
        (["tests/unit/test_foo.py"], True),
        (["-k", "pagination", "tests/unit/"], True),
        (["--no-cov"], False),
        (["path/with/sep"], True),
    ],
)
def test_has_explicit_targets(argv, expected):
    assert tests_runner._has_explicit_targets(argv) is expected


@pytest.mark.parametrize(
    "argv,has_targets,expected_extra,expected_env",
    [
        pytest.param(
            [],
            True,
            ["-m", "e2e or not e2e", "--no-cov"],
            "1",
            id="targets-override-default-marker-with-every-marker",
        ),
        pytest.param(
            ["--no-cov"],
            True,
            ["-m", "e2e or not e2e", "--no-cov"],
            "1",
            id="targets-preserve-no-cov",
        ),
        pytest.param(
            ["--e2e"],
            True,
            ["-m", "e2e", "--no-cov"],
            "1",
            id="targets-plus-e2e-still-applies-e2e-marker",
        ),
    ],
)
def test_build_marker_args_with_targets(
    argv, has_targets, expected_extra, expected_env
):
    extra = tests_runner._build_marker_args(argv, has_targets=has_targets)

    assert extra == expected_extra
    assert os.environ.get("E2E_COLLECT") == expected_env


def _collect_only_through_wrapper(target: str) -> tuple[int, list[str]]:
    """Collect ``target`` using the command the wrapper composes for it.

    Asserting the argument list ``_build_marker_args`` returns says nothing
    about what pytest ends up selecting, because ``addopts`` in ``setup.cfg``
    contributes a marker filter of its own. This drives a real pytest in
    collect-only mode so the *effective* selection is what gets pinned.

    Composing the command is also what sets ``E2E_COLLECT`` and
    ``SANDBOX_COLLECT`` on this process, and the child inherits them from the
    ambient environment — that is what lets it look inside ``tests/e2e/`` and
    ``tests/sandbox/`` at all, so passing an explicit ``env=`` here would break
    collection for reasons invisible at the call site. They are cleared once
    the child has them, to keep the side effect from outliving the call.
    """
    argv = [target, "--collect-only", "-q"]
    cmd = tests_runner._compose_cmd(argv, has_targets=True)
    try:
        collected = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    finally:
        os.environ.pop("E2E_COLLECT", None)
        os.environ.pop("SANDBOX_COLLECT", None)
    node_ids = [line for line in collected.stdout.splitlines() if "::" in line]
    return collected.returncode, node_ids


# Each collect spawns a pytest that imports the whole SDK, which the 5 s
# project-wide default does not budget for. Sharing the file-target collect
# across both selection tests keeps one spawn out of the unit tier.
@pytest.fixture(scope="module")
def e2e_file_collection() -> tuple[int, list[str]]:
    assert (
        REPO_ROOT / E2E_TARGET
    ).exists(), f"{E2E_TARGET} is gone; the selection tests need a real e2e file"
    return _collect_only_through_wrapper(E2E_TARGET)


@pytest.mark.timeout(30)
def test_explicit_e2e_file_target_is_selected_without_the_e2e_flag(
    e2e_file_collection,
):
    returncode, node_ids = e2e_file_collection

    assert returncode == 0
    assert node_ids


@pytest.mark.timeout(30)
def test_explicit_e2e_nodeid_target_is_selected_without_the_e2e_flag(
    e2e_file_collection,
):
    _, node_ids = e2e_file_collection
    assert node_ids, f"{E2E_TARGET} selected nothing, so there is no nodeid to try"

    returncode, selected = _collect_only_through_wrapper(node_ids[0])

    assert returncode == 0
    assert selected == [node_ids[0]]


@pytest.mark.timeout(30)
def test_explicit_sandbox_target_is_still_selected():
    """Sandbox targets used to be selected by the *absence* of a ``-m``.

    They are now selected by a tautological marker expression instead, and an
    argument-list assertion cannot tell those two apart.
    """
    assert (REPO_ROOT / SANDBOX_TARGET).exists()

    returncode, node_ids = _collect_only_through_wrapper(SANDBOX_TARGET)

    assert returncode == 0
    assert node_ids


@pytest.mark.timeout(30)
def test_short_mode_reports_a_run_that_selected_nothing():
    """A classifier returning True is not evidence that the line is printed.

    ``--short`` keeps only the lines the classifier accepts, so a run that
    selects nothing has to survive that filter or it exits non-zero with an
    empty terminal — the silence that let the marker defect go unnoticed.
    """
    output = tests_runner.call_pytest_short(
        [
            str(REPO_ROOT / "tests" / "tools" / "test_tests_filter.py"),
            "-k",
            "no_such_test",
        ]
    )

    assert output["status"] == "failed"
    assert output["summary"].strip()


def test_compose_cmd_drops_root_when_targets_present():
    argv = ["tests/unit/test_foo.py"]
    cmd = tests_runner._compose_cmd(argv, has_targets=True)

    assert "." not in cmd
    assert "tests/unit/test_foo.py" in cmd


def test_compose_cmd_adds_root_when_no_targets():
    argv: list[str] = []
    cmd = tests_runner._compose_cmd(argv, has_targets=False)

    assert "." in cmd


@pytest.mark.parametrize(
    "argv,expected_extra,expected_argv",
    [
        pytest.param(
            ["--sandbox"],
            ["-m", "sandbox_readonly", "--no-cov", "-s"],
            [],
            id="bare-sandbox-aliases-readonly",
        ),
        pytest.param(
            ["--sandbox=readonly"],
            ["-m", "sandbox_readonly", "--no-cov", "-s"],
            [],
            id="sandbox-readonly",
        ),
        pytest.param(
            ["--sandbox=reachability"],
            ["-m", "sandbox_reachability", "--no-cov", "-s"],
            [],
            id="sandbox-reachability",
        ),
        pytest.param(
            ["--sandbox=mutating"],
            ["-m", "sandbox_mutating", "--no-cov", "-s"],
            [],
            id="sandbox-mutating",
        ),
    ],
)
def test_build_marker_args_sandbox(argv, expected_extra, expected_argv):
    extra = tests_runner._build_marker_args(argv)

    assert extra == expected_extra
    assert os.environ.get("SANDBOX_COLLECT") == "1"
    assert argv == expected_argv


def test_build_marker_args_sandbox_disables_coverage():
    extra = tests_runner._build_marker_args(["--sandbox=readonly"])

    assert "--no-cov" in extra


def test_build_marker_args_sandbox_disables_output_capture():
    """Sandbox tiers are interactive (browser login prompts); pytest must not
    capture stdout/stderr or the operator never sees the prompt."""
    extra = tests_runner._build_marker_args(["--sandbox=mutating"])

    assert "-s" in extra


def test_build_marker_args_targets_also_set_sandbox_collect():
    argv = ["tests/sandbox/reachability/test_smoke.py"]
    tests_runner._build_marker_args(argv, has_targets=True)

    assert os.environ.get("SANDBOX_COLLECT") == "1"


def test_conftest_excludes_sandbox_without_sandbox_collect():
    import tests.conftest as conftest_mod

    assert hasattr(conftest_mod, "collect_ignore_glob")
    assert "sandbox/*" in conftest_mod.collect_ignore_glob


def test_build_marker_args_targets_also_set_artifact_collect():
    tests_runner._build_marker_args(["tests/artifacts"], has_targets=True)

    assert os.environ.get("ARTIFACT_COLLECT") == "1"


@pytest.mark.parametrize(
    "target",
    ["tests/artifacts/test_artifact_metadata.py::test_x", "./tests/artifacts/"],
)
def test_a_target_inside_the_artifact_tier_collects_it(target):
    tests_runner._build_marker_args([target], has_targets=True)

    assert os.environ.get("ARTIFACT_COLLECT") == "1"


@pytest.mark.parametrize("target", ["tests/", "tests/test_package_metadata.py"])
def test_a_target_outside_the_artifact_tier_does_not_collect_it(target):
    tests_runner._build_marker_args([target], has_targets=True)

    assert "ARTIFACT_COLLECT" not in os.environ


def test_default_run_does_not_collect_the_artifact_tier():
    tests_runner._build_marker_args([])

    assert "ARTIFACT_COLLECT" not in os.environ


def test_all_run_does_not_collect_the_artifact_tier():
    tests_runner._build_marker_args(["--all"])

    assert "ARTIFACT_COLLECT" not in os.environ


def test_conftest_excludes_artifacts_without_artifact_collect():
    import tests.conftest as conftest_mod

    assert hasattr(conftest_mod, "collect_ignore_glob")
    assert "artifacts/*" in conftest_mod.collect_ignore_glob
