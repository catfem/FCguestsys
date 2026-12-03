"""Domain errors, translated to HTTP responses by the API layer.

Every error carries a stable ``code`` (and the ``params`` used in its message) next to the
English ``message``, so clients can show the error in the user's own language.
Response body: ``{"detail": message, "code": code, "params": {...}}``.
"""

from __future__ import annotations

from typing import Any


class ServiceError(Exception):
    status_code = 400
    default_code = "error"

    def __init__(self, message: str, code: str | None = None, **params: Any) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.params = params

    def to_body(self) -> dict[str, Any]:
        return {"detail": self.message, "code": self.code, "params": self.params}


class NotFoundError(ServiceError):
    status_code = 404
    default_code = "not_found"


class ConflictError(ServiceError):
    status_code = 409
    default_code = "conflict"


class InvalidInputError(ServiceError):
    status_code = 422
    default_code = "invalid_input"


class AuthenticationError(ServiceError):
    status_code = 401
    default_code = "login_required"


class ForbiddenError(ServiceError):
    status_code = 403
    default_code = "forbidden"


class RateLimitedError(ServiceError):
    status_code = 429
    default_code = "too_many_attempts"


class PayloadTooLargeError(ServiceError):
    status_code = 413
    default_code = "image_too_large"
