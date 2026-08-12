"""Architecture invariant: every concrete exception in _exceptions.py must inherit from SmartbrokerApiError."""

import inspect

from smartbroker_plus_sdk import AuthenticationError, SmartbrokerApiError
from smartbroker_plus_sdk import AuthorizationCodeRejectedError
import smartbroker_plus_sdk._exceptions as _exc_module


def _defined_in_exceptions_module(obj: object) -> bool:
    return (
        inspect.isclass(obj) and getattr(obj, "__module__", "") == _exc_module.__name__
    )


def _is_concrete_exception(obj: object) -> bool:
    """Return True if obj is a concrete (non-abstract) exception subclass defined in _exceptions."""
    if not _defined_in_exceptions_module(obj):
        return False
    assert inspect.isclass(obj)
    return issubclass(obj, Exception) and not inspect.isabstract(obj)


class TestClosedExceptionHierarchy:
    """Every concrete exception defined in _exceptions.py must be a SmartbrokerApiError subclass."""

    def test_all_concrete_exceptions_inherit_from_smartbroker_api_error(
        self,
    ) -> None:
        violations: list[str] = []
        for name, obj in inspect.getmembers(_exc_module, _is_concrete_exception):
            if obj is SmartbrokerApiError:
                continue
            if not issubclass(obj, SmartbrokerApiError):
                violations.append(name)
        assert not violations, (
            "Concrete exceptions not inheriting from SmartbrokerApiError:\n"
            + "\n".join(violations)
        )

    def test_a_rejected_authorization_code_is_an_authentication_error(self) -> None:
        assert issubclass(AuthorizationCodeRejectedError, AuthenticationError)
