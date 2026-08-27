"""Application exception taxonomy.

Every failure the API can produce is one of these. They carry an HTTP status and
a stable machine-readable ``code`` so that a frontend can branch on the code
rather than string-matching the message -- the message is for humans and may be
reworded, the code is a contract.

Raising these from the service layer keeps the routers thin: a router never
constructs an HTTP error itself, it lets the exception handlers in ``main.py``
translate a domain exception into the standard error envelope.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class. Never raised directly; subclasses carry the specifics."""

    status_code: int = 500
    code: str = "internal_error"
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    message = "The requested resource was not found."

    def __init__(self, resource: str, identifier: Any) -> None:
        super().__init__(
            f"{resource} '{identifier}' was not found.",
            details={"resource": resource, "identifier": str(identifier)},
        )


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"
    message = "The request parameters were invalid."


class InsufficientDataError(AppError):
    """Raised when a metric cannot be computed from the available sample.

    Distinct from NotFound: the entity exists, but a qualification threshold
    (minimum innings, minimum balls) is not met, so returning a number would be
    misleading. The frontend shows "not enough data" rather than a 404.
    """

    status_code = 422
    code = "insufficient_data"
    message = "Not enough data to compute this metric reliably."


class ModelNotLoadedError(AppError):
    """An analytics model artefact is required but was not found on disk."""

    status_code = 503
    code = "model_unavailable"
    message = "An analytics model is not available. Run the training step."
