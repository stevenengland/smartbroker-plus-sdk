"""SDK exception hierarchy for Smartbroker+ API errors."""

from enum import Enum
from typing import Optional, TypedDict, Unpack

from smartbroker_plus_sdk._models._common import ProblemDetail


class SessionInvalidCause(Enum):
    """Why an OAuth session is no longer valid.

    ``SERVER_SESSION_REVOKED`` covers the Keycloak ``invalid_grant`` /
    ``"Session not active"`` surface observed in sandbox: the local
    refresh JWT may still be within its ``exp`` window but the
    server-side SSO session has been revoked.

    ``REFRESH_JWT_EXPIRED`` covers the ``invalid_grant`` /
    ``"Token is not active"`` surface, observed against a real server
    with an aged-out refresh token. What the phrasing means server-side
    is not established; only the wire response is (see PRD old#622).

    ``UNKNOWN`` is the explicit fallback for any other
    ``invalid_grant`` response shape.
    """

    REFRESH_JWT_EXPIRED = "refresh_jwt_expired"
    SERVER_SESSION_REVOKED = "server_session_revoked"
    UNKNOWN = "unknown"


class BaseArguments(TypedDict, total=False):
    """The base keyword arguments a subclass with its own passes on."""

    problem_detail: Optional[ProblemDetail]
    status_code: Optional[int]
    response_content_type: Optional[str]
    response_excerpt: Optional[str]


def _parse_violation_pair(entry: object) -> Optional[tuple[str, str]]:
    if not isinstance(entry, dict):
        return None
    attribute = entry.get("attribute")
    message = entry.get("message")
    if not (isinstance(attribute, str) and isinstance(message, str)):
        return None
    return attribute, message


def _get_violations_list(problem_detail: ProblemDetail) -> list[object]:
    raw = (problem_detail.properties or {}).get("violations")
    return raw if isinstance(raw, list) else []


def _extract_violations(problem_detail: ProblemDetail) -> list[tuple[str, str]]:
    try:
        raw_violations = _get_violations_list(problem_detail)
    except Exception:
        return []
    pairs = (_parse_violation_pair(entry) for entry in raw_violations)
    return [pair for pair in pairs if pair is not None]


def bare_message(code: int, content_type: Optional[str] = None) -> str:
    """The message for a failure the vendor put no words to.

    Args:
        code: The HTTP status to name.
        content_type: The media type to name, or ``None``. The API mapping
            passes none for a genuine problem document; the login-server
            mapping passes the type of every error response.

    Returns:
        ``HTTP <code>``, followed by the content type when there is one.
    """
    if content_type is None:
        return f"HTTP {code}"
    return f"HTTP {code} ({content_type})"


def _problem_message(problem_detail: ProblemDetail, content_type: Optional[str]) -> str:
    wording = ": ".join(filter(None, (problem_detail.title, problem_detail.detail)))
    violations = _extract_violations(problem_detail)
    if not violations:
        return wording or bare_message(problem_detail.status, content_type)
    violation_str = ", ".join(f"{attr}={msg}" for attr, msg in violations)
    prefix = wording or bare_message(problem_detail.status)
    return f"{prefix}; violations: {violation_str}"


class SmartbrokerApiError(Exception):
    """Base exception for all Smartbroker+ API errors.

    Attributes:
        message_key: The vendor ``messageKey`` identifying which refusal
            this is, or ``None`` for a keyless refusal and for a failure
            that carried no problem body at all. The key-to-class map is
            partial by design, so reading the key is the supported way to
            tell apart refusals that share an exception class — see
            ``docs/decisions/exposed-message-key-over-exhaustive-refusal-classes.md``.
        problem_detail: The RFC 9457 problem body the vendor answered
            with, or ``None`` when none was readable. It carries what the
            vendor said *about* the refusal — the title, the detail, the
            status and the field-level violations — and stays the route
            to all of that.
        status_code: The HTTP status of the response this exception was
            built from, or ``None`` when no response produced it — a
            transport failure or an exhausted retry. It is the status on
            the wire, never the one a problem
            body claims: ``problem_detail.status`` keeps that, and the
            two can disagree behind an intermediary. See
            ``docs/decisions/exposed-wire-status-and-final-attempt-over-cause-chains.md``.
        response_content_type: The lower-case ``type/subtype`` of an error
            response. ``None`` when the response named no well-formed type,
            when the API answered with a problem document sent as
            ``application/problem+json``, and when no error response
            produced the exception. An error response of the login server
            fills it, ``application/problem+json`` included.
        response_excerpt: One bounded line about the body of such a
            response, showing only values known to be safe. ``None`` when
            the API answered with a problem document sent as
            ``application/problem+json``, when no error response produced
            the exception, and when the body is empty or was never read.
            A missing content type does not make it ``None``. An error
            response of the login server fills it whenever the body was
            read and is not empty. It is text for logs and is not meant to
            be parsed. A vendor ``title`` or ``detail`` can still appear
            unmasked in ``str(exc)``. The login server's ``error`` and
            ``error_description`` can too, also in
            ``SessionInvalidError.server_message``. See
            ``docs/decisions/fail-closed-error-excerpt-over-body-masking.md``.
    """

    def __init__(
        self,
        message: str = "",
        problem_detail: Optional[ProblemDetail] = None,
        *,
        status_code: Optional[int] = None,
        response_content_type: Optional[str] = None,
        response_excerpt: Optional[str] = None,
    ) -> None:
        self.problem_detail = problem_detail
        self.status_code = status_code
        self.response_content_type = response_content_type
        self.response_excerpt = response_excerpt
        if not message and problem_detail:
            message = _problem_message(problem_detail, response_content_type)
        super().__init__(message)

    @property
    def message_key(self) -> Optional[str]:
        """The vendor messageKey identifying this refusal, if any."""
        if self.problem_detail is None:
            return None
        return self.problem_detail.message_key


def base_arguments_of(error: SmartbrokerApiError) -> BaseArguments:
    """The base keyword arguments that carry ``error``'s facts onto a copy."""
    return BaseArguments(
        problem_detail=error.problem_detail,
        status_code=error.status_code,
        response_content_type=error.response_content_type,
        response_excerpt=error.response_excerpt,
    )


class AuthenticationError(SmartbrokerApiError):
    """Raised on HTTP 401 — invalid or expired credentials."""


class AuthorizationError(SmartbrokerApiError):
    """Raised on HTTP 403 — insufficient permissions."""


class NotFoundError(SmartbrokerApiError):
    """Raised on HTTP 404 — requested resource does not exist."""


class ValidationError(SmartbrokerApiError):
    """Raised on HTTP 400/412 — request validation failed."""


class OrderRejectedError(ValidationError):
    """Raised when the vendor rejects an order (messageKey: ORDER_REJECTED)."""


class InsufficientBalanceError(ValidationError):
    """Raised when the sell balance is insufficient (messageKey: INSUFFICIENT_BALANCE)."""


class BuyingPowerExceededError(ValidationError):
    """Raised when buying power is exceeded (messageKey: BUYINGPOWER_EXCEEDED)."""


class InvalidLimitStepError(ValidationError):
    """Raised when the limit price does not match the required step size.

    Covers messageKeys: FALSELIMITSTEP, FALSELIMITSTEP_TRAILSTOP.
    """


class StopLimitTooLowError(ValidationError):
    """Raised when the stop-limit price is below the allowed minimum (messageKey: STOPLIMIT_LOW)."""


class MinimumInvestmentNotReachedError(ValidationError):
    """Raised when the investment amount is below the minimum (messageKey: MININVAMT_NOTREACHED)."""


class PennyStockLimitRequiredError(ValidationError):
    """Raised when a limit order is mandatory for penny stocks (messageKey: PENNYSTOCKS_MANDATORYLIMIT)."""


class NumbersNotAllowedError(ValidationError):
    """Raised when numeric characters are not permitted in the given field (messageKey: NUMBERS_NOT_ALLOWED)."""


class TurboCertificateNotAllowedError(ValidationError):
    """Raised when turbo-certificate trading is not permitted without the required quiz (messageKey: TURBOCERTIFICATE_NOT_ALLOWED)."""


class MinimumInvestmentExceedsBuyingPowerError(ValidationError):
    """Raised when the minimum investment amount exceeds the available buying power (messageKey: MININVAMOUNT_EXCEEDS_BP)."""


class PriceQueryFailedError(SmartbrokerApiError):
    """Raised when the vendor could not obtain a live price (messageKey: REQUEST_ERROR).

    The request itself was well-formed, so this sits beside
    :class:`ValidationError` rather than under it: the caller has
    nothing to correct. The vendor's own detail asks for a retry, and
    the SDK leaves that decision to the caller.

    The key does not say *why* the quote failed. A venue outside its
    trading hours answers with it, and so does a transient failure of
    the quote path while the venue is open; the response carries nothing
    that tells the two apart, and the tradeability endpoint keeps
    listing the venue either way. Reading "the venue is closed" out of
    this exception would therefore over-claim. See
    ``docs/api_official/documentation_issues.md``.
    """


class ServerError(SmartbrokerApiError):
    """Raised on HTTP 5xx — vendor server-side failure."""


class SessionInvalidError(AuthenticationError):
    """Raised when the OAuth session is no longer accepted by the auth server.

    Typically surfaces as a Keycloak ``400 invalid_grant`` from the
    refresh-token exchange. The ``cause`` attribute classifies the
    underlying reason, and ``status_code`` carries the status the token
    endpoint answered with. ``server_message`` carries the authorization
    server's own ``error: description`` apart from the recovery advice the
    message adds, so a caller can show it without parsing the message.
    """

    def __init__(
        self,
        message: str = "",
        *,
        cause: SessionInvalidCause,
        server_message: Optional[str] = None,
        **base_arguments: Unpack[BaseArguments],
    ) -> None:
        super().__init__(message, **base_arguments)
        self.cause = cause
        self.server_message = server_message


class AuthorizationCodeRejectedError(AuthenticationError):
    """Raised when the authorization server refuses an authorization code.

    Surfaces as a Keycloak ``400 invalid_grant`` from the
    authorization-code exchange — an unusable code, or a redirect URI
    that does not match the one the code was issued against. Distinct
    from :class:`SessionInvalidError`: the session is not the problem,
    so logging in again is not automatically the remedy. The message
    carries the server's ``error`` and ``error_description`` verbatim.
    """


class RetryExhaustedError(SmartbrokerApiError):
    """Raised when all retry attempts have been exhausted.

    Carries nothing of its own beyond the message: ``status_code``,
    ``message_key``, ``problem_detail``, ``response_content_type`` and
    ``response_excerpt`` stay empty, and every fact about how the request
    ended is read from ``last_error``.

    Attributes:
        last_error: The SDK exception the final attempt raised. Never
            ``None``, and the same object as ``__cause__``. Today it is
            a :class:`ServerError` or a :class:`NetworkError`; it is
            typed as the base class so that retrying a further class
            later is not a breaking change. Earlier attempts are not
            kept.
    """

    def __init__(self, message: str = "", *, last_error: SmartbrokerApiError) -> None:
        super().__init__(message)
        self.last_error = last_error


class NetworkError(SmartbrokerApiError):
    """Raised when a request never reached a response.

    Covers the connect, timeout, protocol and proxy failures that the
    underlying HTTP client raises before any status code exists. The
    originating client exception is preserved as ``__cause__``.

    Distinct from :class:`RetryExhaustedError`, which reports that a
    safe method's retries were spent. A non-safe method is never
    retried, so its transport failure surfaces here on the first
    attempt.

    Attributes:
        retryable: Whether replaying the request could succeed. False
            for a failure a replay cannot fix — an unusable base URL,
            a request the client rejected before sending, a redirect
            loop — which a safe method reports at once rather than
            retrying.
    """

    def __init__(
        self,
        message: str = "",
        problem_detail: Optional[ProblemDetail] = None,
        *,
        retryable: bool = True,
    ) -> None:
        super().__init__(message, problem_detail)
        self.retryable = retryable


class ResponseParseError(SmartbrokerApiError):
    """Raised when a successful response carries an unusable body.

    Covers both a body that is not valid JSON — a proxy error page in
    place of the API's answer — and a body whose JSON does not satisfy
    the expected model. The originating parser exception is preserved
    as ``__cause__``.

    Attributes:
        status_code: The HTTP status the unusable body arrived with.
    """

    status_code: int

    def __init__(
        self,
        message: str = "",
        *,
        status_code: int,
        problem_detail: Optional[ProblemDetail] = None,
    ) -> None:
        super().__init__(
            message, problem_detail=problem_detail, status_code=status_code
        )
