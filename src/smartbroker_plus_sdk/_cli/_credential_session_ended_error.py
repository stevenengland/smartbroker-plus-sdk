"""CredentialSessionEndedError — an ended session on one named credential."""

from smartbroker_plus_sdk._exceptions import SessionInvalidError


class CredentialSessionEndedError(SessionInvalidError):
    """An ended session, carrying the steps that recover that credential.

    The generic guidance names the unqualified ``auth logout``, which acts
    on the active credential. A command that targets another one by alias
    raises this instead, so the operator is not told to remove the
    credential that still works.

    Attributes:
        recovery: The sentence naming the commands that recover the target.
    """

    def __init__(self, source: SessionInvalidError, recovery: str) -> None:
        super().__init__(
            str(source),
            cause=source.cause,
            problem_detail=source.problem_detail,
            status_code=source.status_code,
            response_content_type=source.response_content_type,
            response_excerpt=source.response_excerpt,
            server_message=source.server_message,
        )
        self.recovery = recovery
