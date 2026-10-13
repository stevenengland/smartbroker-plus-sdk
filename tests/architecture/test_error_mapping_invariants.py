"""Architecture invariants for centralized error mapping (issue #68)."""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

import ast
import pathlib

import httpx
import pytest

from tests.architecture._ast_support import (  # private-import-allow: test-suite-internal helper
    parse_module,
)

from smartbroker_plus_sdk import (
    InvalidLimitStepError,
    MinimumInvestmentNotReachedError,
    NumbersNotAllowedError,
    PennyStockLimitRequiredError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk import StopLimitTooLowError, ValidationError
from smartbroker_plus_sdk import ProblemDetail, SessionInvalidError, TwoFactorError
from smartbroker_plus_sdk._error_mapping import (
    _MESSAGE_KEY_MAP,
    _STATUS_CODE_EXCEPTION_MAP,
    exception_for_response,
)

_SRC_ROOT = pathlib.Path(__file__).parents[2] / "src"
_PKG = _SRC_ROOT / "smartbroker_plus_sdk"

_ERROR_MAPPING_REL = "_error_mapping.py"

_LEGACY_SYMBOLS = frozenset(
    {
        "_STATUS_EXCEPTION_MAP",
        "_raise_for_status",
    }
)

# Vendor error mapping belongs to _error_mapping.py; the exception module
# defines the hierarchy only. `map_message_key_to_exception` is the mapper
# the centralisation superseded — it must not come back either.
_MAPPING_OWNED_SYMBOLS = frozenset(
    {
        "_MESSAGE_KEY_MAP",
        "map_message_key_to_exception",
    }
)

# `_transport/_translation.py` is the shared translation boundary: it maps
# a response-bearing client error by status on behalf of both egress points,
# so it holds the import rather than each of them holding it separately.
_PERMITTED_CALLERS = frozenset(
    {
        "_transport/_translation.py",
        "_transport/_http_transport.py",
        "_auth/_two_factor.py",
        "_auth/_two_factor_async.py",
    }
)

_NEW_VALIDATION_SUBCLASSES = [
    pytest.param(InvalidLimitStepError, id="InvalidLimitStepError"),
    pytest.param(StopLimitTooLowError, id="StopLimitTooLowError"),
    pytest.param(
        MinimumInvestmentNotReachedError, id="MinimumInvestmentNotReachedError"
    ),
    pytest.param(PennyStockLimitRequiredError, id="PennyStockLimitRequiredError"),
    pytest.param(NumbersNotAllowedError, id="NumbersNotAllowedError"),
]


def _plain_assign_names(tree: ast.AST) -> list[str]:
    return [
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    ]


def _ann_assign_names(tree: ast.AST) -> list[str]:
    return [
        node.target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    ]


def _assignment_targets(tree: ast.AST) -> list[str]:
    return _plain_assign_names(tree) + _ann_assign_names(tree)


def _from_import_has_exception_for_response(node: ast.ImportFrom) -> bool:
    return any(alias.name == "exception_for_response" for alias in node.names)


def _module_import_has_error_mapping(node: ast.Import) -> bool:
    return any("_error_mapping" in alias.name for alias in node.names)


def _imports_exception_for_response(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and _from_import_has_exception_for_response(
            node
        ):
            return True
        if isinstance(node, ast.Import) and _module_import_has_error_mapping(node):
            return True
    return False


_FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)


def _function_names(tree: ast.AST) -> list[str]:
    return [node.name for node in ast.walk(tree) if isinstance(node, _FUNCTION_NODES)]


def _defined_names(path: pathlib.Path) -> set[str]:
    tree = parse_module(path)
    return set(_assignment_targets(tree)) | set(_function_names(tree))


def _modules_outside_error_mapping() -> list[tuple[str, pathlib.Path]]:
    return [
        (path.relative_to(_PKG).as_posix(), path)
        for path in sorted(_PKG.rglob("*.py"))
        if path.relative_to(_PKG).as_posix() != _ERROR_MAPPING_REL
    ]


def _symbols_defined_outside_error_mapping(symbols: frozenset[str]) -> list[str]:
    violations: list[str] = []
    for rel, path in _modules_outside_error_mapping():
        defined = _defined_names(path)
        violations.extend(f"{rel}: defines '{sym}'" for sym in symbols & defined)
    return violations


def _ownership_report(header: str, violations: list[str]) -> str:
    return "\n".join([header, *violations])


class TestSingleStatusCodeMappingSource:
    """Legacy error-mapping symbols must not exist outside _error_mapping.py."""

    def test_legacy_symbols_not_defined_outside_error_mapping(self) -> None:
        violations = _symbols_defined_outside_error_mapping(_LEGACY_SYMBOLS)

        assert not violations, _ownership_report(
            "Legacy error-mapping symbols found outside _error_mapping.py:",
            violations,
        )


class TestVendorKeyTableOwnership:
    """The vendor key table is defined only in _error_mapping.py."""

    def test_mapping_symbols_not_defined_outside_error_mapping(self) -> None:
        violations = _symbols_defined_outside_error_mapping(_MAPPING_OWNED_SYMBOLS)

        assert not violations, _ownership_report(
            "Vendor error mapping found outside _error_mapping.py:",
            violations,
        )


class TestOneErrorTranslationEntryPoint:
    """Only permitted files may import exception_for_response."""

    def test_only_permitted_files_import_exception_for_response(self) -> None:
        violations: list[str] = []
        for path in sorted(_PKG.rglob("*.py")):
            rel = path.relative_to(_PKG).as_posix()
            if rel == _ERROR_MAPPING_REL:
                continue
            tree = parse_module(path)
            if _imports_exception_for_response(tree) and rel not in _PERMITTED_CALLERS:
                violations.append(rel)
        assert not violations, (
            "Files importing exception_for_response outside permitted set:\n"
            + "\n".join(violations)
        )


class TestNewVendorCodeSubclassHierarchy:
    """New ValidationError subclasses must be caught by except ValidationError."""

    @pytest.mark.parametrize("exc_class", _NEW_VALIDATION_SUBCLASSES)
    def test_is_subclass_of_validation_error(self, exc_class: type) -> None:
        assert issubclass(exc_class, ValidationError)


class TestExceptionForResponseReturns:
    """exception_for_response must return a SmartbrokerApiError, not raise."""

    def test_returns_api_error_instance(self) -> None:
        req = httpx.Request("GET", "/")
        resp = httpx.Response(400, text="error", request=req)
        exc = exception_for_response(resp)
        assert isinstance(exc, SmartbrokerApiError)


def _class_name(exc_class: type[SmartbrokerApiError]) -> str:
    return exc_class.__name__


_FACTORY_MAPPED_CLASSES = sorted(
    frozenset(_MESSAGE_KEY_MAP.values())
    | frozenset(_STATUS_CODE_EXCEPTION_MAP.values()),
    key=_class_name,
)


def _constructible_from_problem_detail(exc_class: type[SmartbrokerApiError]) -> bool:
    """Whether the polymorphic factory can build *exc_class* on its own.

    The factory is declared over ``type[SmartbrokerApiError]`` and passes
    nothing but a message or a problem detail, plus the response status.
    A subclass that requires any further argument narrows the signature
    its base class accepts, and the resulting ``TypeError`` is invisible to the type checkers.
    """
    detail = ProblemDetail(title="probe", status=400)
    try:
        exc_class(problem_detail=detail, status_code=detail.status)
        exc_class("probe", status_code=detail.status)
    except TypeError:
        return False
    return True


class TestFactoryConstructibility:
    """Every mapped class must be buildable from a problem detail alone."""

    @pytest.mark.parametrize(
        "exc_class",
        _FACTORY_MAPPED_CLASSES,
        ids=[_class_name(exc) for exc in _FACTORY_MAPPED_CLASSES],
    )
    def test_mapped_class_is_constructible_from_a_problem_detail(
        self, exc_class: type[SmartbrokerApiError]
    ) -> None:
        assert _constructible_from_problem_detail(exc_class)

    @pytest.mark.parametrize(
        "exc_class",
        [SessionInvalidError, TwoFactorError],
        ids=["SessionInvalidError", "TwoFactorError"],
    )
    def test_a_cause_requiring_class_is_rejected(
        self, exc_class: type[SmartbrokerApiError]
    ) -> None:
        assert not _constructible_from_problem_detail(exc_class)
