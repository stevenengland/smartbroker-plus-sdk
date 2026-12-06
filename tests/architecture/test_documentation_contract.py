"""The repository's own documentation, checked as an executable contract."""

import ast
import importlib
import os
import pathlib
from typing import Iterable
from urllib.parse import unquote

import httpx
import pytest
import yaml
from typer._click import (  # private-import-allow: Typer vendors its own click
    exceptions as typer_exceptions,
)

from smartbroker_plus_sdk import SmartbrokerClient, resolve_cache_dir
from smartbroker_plus_sdk._cli._entrypoint import (  # private-import-allow: the hint the missing-extra shim prints, pinned against the docs
    _INSTALL_HINT,
)
from tests.architecture import (
    _doc_sources,
)
from tests.architecture._heading_anchors import anchors_of

_VENDOR_MIRROR = pathlib.Path("docs/api_official/_vendor")
_UNREACHABLE = "https://example.invalid"
_SDK_MODULES = ("smartbroker_plus_sdk", "smartbroker_plus_sdk.exceptions")
_ENCODING = "utf-8"
_MARKDOWN = ".md"
_README = pathlib.Path("README.md")
_SDK_INSTALL = "pip install smartbroker-plus-sdk"
_WRONG_CACHE_PATH = "smartbroker-plus-sdk/tokens.json"
_INTAKE_FILES = (
    pathlib.Path(".github/ISSUE_TEMPLATE/bug_report.md"),
    pathlib.Path("SECURITY.md"),
)
_HOOK_CONFIG = pathlib.Path(".pre-commit-config.yaml")
_HOOK_GUIDES = (pathlib.Path("CONTRIBUTING.md"), pathlib.Path("docs/development.md"))
_SENSITIVE_SUBJECTS = (
    "credential",
    "token",
    "account number",
    "portfolio id",
    "response bod",
)


def _unresolved_fragments(
    links: Iterable[_doc_sources.Link],
) -> list[_doc_sources.Link]:
    """Return the links whose fragment names no heading of their markdown target.

    Only the fragment is judged here. A link whose file is missing belongs to
    the path check, and a fragment on another kind of file, such as a GitHub
    line anchor on a source file, is left alone.
    """
    anchors: dict[pathlib.Path, frozenset[str]] = {}
    unresolved = []
    for link in filter(_has_checkable_fragment, links):
        destination = link.destination()
        if destination not in anchors:
            anchors[destination] = anchors_of(_doc_sources.read_lines(destination))
        if unquote(link.fragment) not in anchors[destination]:
            unresolved.append(link)
    return unresolved


def _has_checkable_fragment(link: _doc_sources.Link) -> bool:
    """True if a link carries a fragment into a markdown file that exists."""
    destination = link.destination()
    return (
        bool(link.fragment)
        and destination.suffix == _MARKDOWN
        and destination.is_file()
    )


class TestLinkContract:
    """Every local link in governed markdown points at something real."""

    def test_every_local_link_resolves(self) -> None:
        # given
        links = list(_doc_sources.local_links())
        assert links, "no local links harvested — check governed_files()"

        # when
        broken = [
            f"{link.path}:{link.line} -> {link.target}"
            for link in links
            if not link.destination().exists()
        ]

        # then
        assert broken == [], f"these documentation links point at nothing: {broken}"

    def test_a_link_to_this_repository_on_github_is_checked_as_local(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given — an absolute link, as the README uses because PyPI renders it
        page = tmp_path / "page.md"
        page.write_text(
            f"[example]({_doc_sources.OWN_BLOB}examples/sync_quickstart.py)\n",
            encoding=_ENCODING,
        )

        # when
        links = list(_doc_sources.links_in(page))

        # then — it resolves the way a relative link from the repository root would
        assert [(page.parent / link.target).resolve() for link in links] == [
            pathlib.Path("examples/sync_quickstart.py").resolve()
        ]

    def test_every_link_fragment_names_a_heading(self) -> None:
        # given
        links = [link for link in _doc_sources.local_links() if link.fragment]
        assert links, "no fragment links harvested — check links_in()"

        # when
        unresolved = [
            f"{link.path}:{link.line} -> {link.target}#{link.fragment}"
            for link in _unresolved_fragments(links)
        ]

        # then
        assert unresolved == [], f"these fragments name no heading: {unresolved}"

    def test_a_fragment_naming_no_heading_in_another_file_is_rejected(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given
        (tmp_path / "guide.md").write_text("# Guide\n\n## Setup\n", encoding=_ENCODING)
        page = tmp_path / "page.md"
        page.write_text(
            "[ok](guide.md#setup)\n[bad](guide.md#missing)\n", encoding=_ENCODING
        )

        # when
        unresolved = _unresolved_fragments(_doc_sources.links_in(page))

        # then
        assert [(link.line, link.fragment) for link in unresolved] == [(2, "missing")]

    def test_a_fragment_naming_no_heading_in_the_same_file_is_rejected(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given
        page = tmp_path / "page.md"
        page.write_text(
            "## Setup\n\n[ok](#setup)\n[bad](#nowhere)\n", encoding=_ENCODING
        )

        # when
        links = list(_doc_sources.links_in(page))

        # then — same-file links are harvested, and only the bad one is reported
        assert [(link.target, link.fragment) for link in links] == [
            ("", "setup"),
            ("", "nowhere"),
        ]
        assert [
            (link.line, link.fragment) for link in _unresolved_fragments(links)
        ] == [(4, "nowhere")]

    def test_a_fragment_on_a_link_to_this_repository_on_github_is_checked(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given — absolute links, as the README writes them for PyPI
        guide = f"{_doc_sources.OWN_BLOB}docs/development.md"
        page = tmp_path / "page.md"
        page.write_text(
            f"[ok]({guide}#scanning-the-whole-history)\n"
            f"[bad]({guide}#no-such-heading)\n",
            encoding=_ENCODING,
        )

        # when
        unresolved = _unresolved_fragments(_doc_sources.links_in(page))

        # then
        assert [(link.line, link.fragment) for link in unresolved] == [
            (2, "no-such-heading")
        ]

    def test_a_github_link_splits_into_its_file_and_its_fragment(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given
        page = tmp_path / "page.md"
        page.write_text(
            f"[x]({_doc_sources.OWN_BLOB}docs/development.md#scanning-the-whole-history)\n",
            encoding=_ENCODING,
        )

        # when
        links = list(_doc_sources.links_in(page))

        # then — the path resolves on its own, and the fragment is kept apart
        assert [(link.destination(), link.fragment) for link in links] == [
            (
                pathlib.Path("docs/development.md").resolve(),
                "scanning-the-whole-history",
            )
        ]

    def test_a_missing_file_is_left_to_the_path_check(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given
        page = tmp_path / "page.md"
        page.write_text("[x](absent.md#setup)\n", encoding=_ENCODING)

        # when
        links = list(_doc_sources.links_in(page))

        # then
        assert [link.destination().exists() for link in links] == [False]
        assert _unresolved_fragments(links) == []

    def test_a_fragment_on_a_file_that_is_not_markdown_is_not_checked(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given — a GitHub line anchor on a source file
        (tmp_path / "module.py").write_text("x = 1\n", encoding=_ENCODING)
        page = tmp_path / "page.md"
        page.write_text("[x](module.py#L1)\n", encoding=_ENCODING)

        # when / then
        assert _unresolved_fragments(_doc_sources.links_in(page)) == []

    def test_a_percent_encoded_fragment_matches_its_heading(
        self, tmp_path: pathlib.Path
    ) -> None:
        # given
        (tmp_path / "guide.md").write_text("## Über uns\n", encoding=_ENCODING)
        page = tmp_path / "page.md"
        page.write_text("[x](guide.md#%C3%BCber-uns)\n", encoding=_ENCODING)

        # when / then
        assert _unresolved_fragments(_doc_sources.links_in(page)) == []

    def test_the_vendor_mirror_is_not_governed(self) -> None:
        # given / when
        mirrored = [
            str(path)
            for path in _doc_sources.governed_files()
            if _VENDOR_MIRROR in path.parents
        ]

        # then
        assert mirrored == [], (
            "the vendor mirror is gitignored and absent in CI; the governed set "
            f"must come from 'git ls-files', not a glob: {mirrored}"
        )


@pytest.fixture()
def unconfigured_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove ambient configuration so parsing reflects the docs, not this machine."""
    for name in list(os.environ):
        if name.startswith(("SMARTBROKER_", "SBP_", "SB_")):
            monkeypatch.delenv(name, raising=False)


class TestHistoricalRecords:
    """History may quote the CLI as it was; it still has to link to real files."""

    @pytest.mark.parametrize(
        "path",
        [
            "CHANGELOG.md",
            "docs/upgrading_to_1_0.md",
            "docs/decisions/2fa-cli-and-token-lifecycle.md",
        ],
    )
    def test_the_historical_records_are_recognised(self, path: str) -> None:
        assert _doc_sources.is_historical_record(pathlib.Path(path))

    @pytest.mark.parametrize(
        "path",
        ["README.md", "docs/development.md", "skills/sbplus/SKILL.md"],
    )
    def test_a_current_document_is_not_historical(self, path: str) -> None:
        assert not _doc_sources.is_historical_record(pathlib.Path(path))

    def test_historical_records_are_exempt_from_the_command_check(self) -> None:
        # given / when
        harvested = {found.path for found in _doc_sources.invocations()}

        # then
        assert not any(_doc_sources.is_historical_record(path) for path in harvested)

    def test_historical_records_are_exempt_from_the_client_call_check(self) -> None:
        # given / when
        harvested = {found.path for found in _doc_sources.client_calls()}

        # then
        assert not any(_doc_sources.is_historical_record(path) for path in harvested)

    def test_historical_records_stay_under_the_link_check(self) -> None:
        # given / when
        linked_from = {link.path for link in _doc_sources.local_links()}

        # then
        assert any(_doc_sources.is_historical_record(path) for path in linked_from)


class TestCommandContract:
    """Every documented invocation parses against the real command tree."""

    def test_every_documented_invocation_parses(
        self,
        unconfigured_environment: None,
    ) -> None:
        # given
        documented = list(_doc_sources.invocations())
        assert documented, "no sbplus invocations harvested"

        # when
        failures = []
        for found in documented:
            try:
                _doc_sources.parse(_doc_sources.to_argv(found.command))
            except typer_exceptions.UsageError as error:
                failures.append(
                    f"{found.path}:{found.line} {found.command} "
                    f"-> {error.format_message()}"
                )

        # then
        assert failures == [], f"documented commands that do not parse: {failures}"

    def test_inline_and_piped_invocations_are_harvested(self) -> None:
        # given a command in a table cell and one on the right of a pipeline
        documented = [found.command for found in _doc_sources.invocations()]

        # then both are seen, not only the ones a code block starts with
        assert "sbplus auth status" in documented
        assert any(
            found.startswith("sbplus orders place") for found in documented
        ), "a pipeline's second stage is a documented invocation too"

    def test_an_option_with_an_environment_fallback_may_be_omitted(
        self,
        unconfigured_environment: None,
    ) -> None:
        # given a command whose --portfolio is documented as an exported envvar
        argv = _doc_sources.to_argv("sbplus positions list")

        # when / then — no exception: the operator guide says to omit the flag
        _doc_sources.parse(argv)

    def test_a_documented_version_invocation_parses(self) -> None:
        # The documentation contract only parses, but click runs an eager
        # option's callback during parsing, and --version finishes the run there.
        _doc_sources.parse(["--version"])

    @pytest.mark.parametrize(
        "command",
        [
            "sbplus auth 2fa create --wait",
            "sbplus orders cancel ORD1 --2fa-token t",
            "sbplus transactions list-pending",
            "sbplus --api-key k auth status",
        ],
    )
    def test_a_removed_spelling_does_not_parse(
        self,
        unconfigured_environment: None,
        command: str,
    ) -> None:
        # given
        argv = _doc_sources.to_argv(command)

        # when / then
        with pytest.raises(typer_exceptions.UsageError):
            _doc_sources.parse(argv)

    def test_an_unknown_option_is_rejected(
        self,
        unconfigured_environment: None,
    ) -> None:
        # given
        argv = _doc_sources.to_argv("sbplus auth status --nonesuch")

        # when / then
        with pytest.raises(typer_exceptions.UsageError):
            _doc_sources.parse(argv)


class TestSnippetContract:
    """Documented Python resolves against the SDK that ships."""

    def test_every_python_block_compiles_and_imports_real_names(self) -> None:
        # given
        blocks = list(_doc_sources.python_blocks())
        assert blocks, "no python blocks harvested"

        # when
        offenders = []
        for block in blocks:
            where = f"{block.path}:{block.line}"
            try:
                tree = ast.parse(block.source, where)
            except SyntaxError as broken:
                offenders.append(f"{where} does not compile: {broken.msg}")
                continue
            offenders.extend(_unknown_sdk_names(tree, where))

        # then
        assert offenders == [], f"documented Python that is not real: {offenders}"

    def test_every_documented_client_call_resolves(self) -> None:
        # given
        client = _documentation_client()
        calls = list(_doc_sources.client_calls())
        assert calls, "no client calls harvested"

        # when
        described = [_unresolved(client, call) for call in calls]
        unresolved = [report for report in described if report is not None]

        # then
        assert (
            unresolved == []
        ), f"documentation names methods the SDK does not have: {unresolved}"

    def test_no_current_document_names_a_removed_cli_spelling(self) -> None:
        # given / when
        taught = [
            f"{use.path}:{use.line} documents {use.parameter}"
            for use in _doc_sources.removed_cli_uses()
        ]

        # then
        assert taught == [], (
            "these spellings were removed and Typer rejects them; only the "
            f"historical records may still name them: {taught}"
        )

    def test_a_removed_spelling_is_reported_in_a_current_document(
        self,
        tmp_path: pathlib.Path,
    ) -> None:
        # given
        document = tmp_path / "guide.md"
        document.write_text(
            "Run `sbplus auth 2fa create`, then pass --2fa-token.\n"
            "Approve what `sbplus transactions list-pending` shows.\n"
            "Pass --api-key or export SMARTBROKER_API_KEY.\n",
            encoding=_ENCODING,
        )

        # when
        found = [
            use.parameter
            for use in _doc_sources.spellings_in(
                document, _doc_sources.REMOVED_CLI_SPELLINGS
            )
        ]

        # then
        assert found == [
            "sbplus auth 2fa",
            "--2fa-token",
            "sbplus transactions",
            "--api-key",
            "SMARTBROKER_API_KEY",
        ]

    def test_a_method_the_sdk_lacks_is_reported(self) -> None:
        # given a documented call that is syntactically perfect and never existed
        call = _doc_sources.ClientCall(pathlib.Path("README.md"), 1, "orders", "create")

        # when
        report = _unresolved(_documentation_client(), call)

        # then
        assert report is not None
        assert "client.orders.create() does not exist" in report

    def test_no_current_example_passes_a_removed_parameter(self) -> None:
        # given / when
        taught = [
            f"{use.path}:{use.line} passes {use.parameter}="
            for use in _doc_sources.removed_parameter_uses()
        ]

        # then
        assert taught == [], (
            "these examples pass a parameter the client constructors no longer "
            f"accept; they raise TypeError: {taught}"
        )


def _documentation_client() -> SmartbrokerClient:
    """Return a client that resolves resources without reaching anything.

    Resources are properties, so a documented method can only be resolved
    against an instance. Construction opens no connection, and the base URL
    is unroutable so a stray call would fail rather than reach the vendor.
    """
    return SmartbrokerClient(
        base_url=_UNREACHABLE,
        token_url=f"{_UNREACHABLE}/token",
        client_id="documentation-contract",
        client_secret="documentation-contract",  # pragma: allowlist secret
        httpx_client=httpx.Client(),
    )


def _unknown_sdk_names(tree: ast.AST, where: str) -> list[str]:
    """Return a report for every SDK name a snippet imports but does not exist."""
    unknown: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in _SDK_MODULES:
            module = importlib.import_module(node.module)
            unknown.extend(
                f"{where} imports {alias.name} from {node.module}, which has no such name"
                for alias in node.names
                if not hasattr(module, alias.name)
            )
    return unknown


def _unresolved(client: SmartbrokerClient, call: _doc_sources.ClientCall) -> str | None:
    """Describe a documented call the real client cannot serve, or None."""
    where = f"{call.path}:{call.line}"
    resource = getattr(client, call.resource, None)
    if resource is None:
        return f"{where} client.{call.resource} — no such resource"
    if not hasattr(resource, call.method):
        return f"{where} client.{call.resource}.{call.method}() does not exist"
    return None


class TestFirstRunContract:
    """The README's first-run instructions match what the code does."""

    def test_readme_states_the_real_install_commands(self) -> None:
        # given / when
        readme = _README.read_text(encoding=_ENCODING)

        # then
        assert _SDK_INSTALL in readme, "the README never says how to install the SDK"
        assert _INSTALL_HINT in readme, (
            "the README must give the same CLI install command the entry point "
            f"prints when the extra is missing: {_INSTALL_HINT}"
        )

    def test_documented_hooks_match_the_configuration(self) -> None:
        # given
        configured = _configured_hook_ids()
        assert configured, "no hook ids read from the pre-commit configuration"

        # when
        undocumented = [
            f"{guide} never names the {identifier} hook"
            for guide in _HOOK_GUIDES
            for identifier in configured
            if identifier not in guide.read_text(encoding=_ENCODING)
        ]

        # then
        assert (
            undocumented == []
        ), f"every configured hook runs on a contributor's commit: {undocumented}"

    def test_readme_quotes_the_real_cache_directory(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # given
        monkeypatch.delenv("SMARTBROKER_CACHE_DIR", raising=False)
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)

        # when
        directory = resolve_cache_dir().name
        readme = _README.read_text(encoding=_ENCODING)

        # then
        assert (
            directory in readme
        ), f"the README does not name the cache directory the CLI uses: {directory}"
        assert _WRONG_CACHE_PATH not in readme, (
            "the README quotes a cache path the CLI never prints: "
            f"{_WRONG_CACHE_PATH}"
        )


class TestIntakeContract:
    """Report intake warns a reporter before they paste anything."""

    def test_report_intake_warns_about_sensitive_data(self) -> None:
        # given / when
        missing = [
            f"{path} never mentions {subject}"
            for path in _INTAKE_FILES
            for subject in _SENSITIVE_SUBJECTS
            if subject not in path.read_text(encoding=_ENCODING).casefold()
        ]

        # then
        assert missing == [], (
            "report intake must warn against sharing each of these before a "
            f"reporter pastes anything: {missing}"
        )


def _configured_hook_ids() -> list[str]:
    """Return every hook id ``pre-commit`` runs on a commit."""
    document = yaml.safe_load(_HOOK_CONFIG.read_text(encoding=_ENCODING))
    return [hook["id"] for repo in document["repos"] for hook in repo["hooks"]]
