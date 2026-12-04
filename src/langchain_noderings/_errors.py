"""Turn SDK exceptions into short messages a model can act on.

Messages never contain the token, request headers or request bodies.
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import ToolException
from noderings import (
    APIConnectionError,
    APIError,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    InternalServerError,
    NodeRingsError,
    NotFoundError,
    PermissionDeniedError,
    QuotaExceededError,
    RateLimitError,
    WaitTimeoutError,
)
from pydantic import ValidationError

PREFIX = "NodeRings error: "

MSG_AUTH = "The NodeRings token is missing, invalid or expired. Ask the user to set NODERINGS_TOKEN to a service-account token."
MSG_BUSY = "Another operation on this resource is still running. Wait and try again."
MSG_RATE = "NodeRings is rate-limiting requests. Wait a minute before retrying."
MSG_DOWN = "NodeRings is not reachable right now. Try again later."


def message_for(exc: BaseException, *, what: str = "resource", ident: str = "") -> str:
    """The message for ``exc``, starting with ``NodeRings error:``."""
    return PREFIX + _body(exc, what=what, ident=ident)


def _error_info(exc: APIError) -> dict[str, str]:
    for d in exc.details:
        if str(d.get("@type", "")).endswith("google.rpc.ErrorInfo"):
            return {str(k): str(v) for k, v in (d.get("metadata") or {}).items()}
    return {}


def _body(exc: BaseException, *, what: str, ident: str) -> str:
    if isinstance(exc, APIError) and exc.reason == "REQUIRES_PORTAL_VERIFICATION":
        url = _error_info(exc).get("portal_url") or "the NodeRings portal"
        return (
            "The card needs 3-D Secure verification, which only the user can do; nothing was charged. Ask them to "
            f"finish the purchase at {url}."
        )
    if isinstance(exc, APIError) and exc.reason == "REAUTH_REQUIRED":
        return (
            "This change needs the user to re-authenticate, which these tools cannot do. Ask the user to make it "
            "in the NodeRings portal (https://noderings.com/organization/domains)."
        )
    if isinstance(exc, AuthenticationError):
        return MSG_AUTH
    if isinstance(exc, PermissionDeniedError):
        code = exc.reason or exc.code.name
        return f"The service account lacks permission for this action ({code}). Ask an organization admin to grant it."
    if isinstance(exc, NotFoundError):
        target = f"{what} {ident}".strip()
        return f"Not found: {target}. List the resources first; do not guess ids."
    if isinstance(exc, QuotaExceededError):
        return f"A plan limit was reached ({exc.reason or 'LIMIT_REACHED'})."
    if isinstance(exc, APIError) and exc.code.name == "ALREADY_EXISTS":
        detail = exc.message.strip().rstrip(".") or f"this {what} already exists"
        return f"Already exists: {detail}. Use the existing one (list them to find it) instead of creating it again."
    if isinstance(exc, ConflictError) or (isinstance(exc, APIError) and exc.is_busy):
        return MSG_BUSY
    if isinstance(exc, RateLimitError):
        return MSG_RATE
    if isinstance(exc, BadRequestError):
        return exc.message.strip() or "The request was rejected as invalid."
    if isinstance(exc, (InternalServerError, APIConnectionError)):
        return MSG_DOWN
    if isinstance(exc, APIError):
        # Another 4xx: the API's own message explains it.
        return exc.message.strip() or f"The request failed (HTTP {exc.status_code})."
    if isinstance(exc, WaitTimeoutError):
        last: Any = exc.last
        vm_id = getattr(last, "id", "") or ident
        return (
            f"The VM was created but did not start within the wait time. Its id is {vm_id}; "
            "check it with noderings_get_virtual_machine."
        )
    if isinstance(exc, ValueError) and "token is required" in str(exc):
        # Raised by the SDK client when NODERINGS_TOKEN is not set.
        return MSG_AUTH
    if isinstance(exc, NodeRingsError):
        return MSG_DOWN
    return "Unexpected error."


def to_tool_exception(exc: BaseException, *, what: str = "resource", ident: str = "") -> ToolException:
    return ToolException(message_for(exc, what=what, ident=ident))


def validation_message(exc: ValidationError) -> str:
    """List invalid fields without echoing the input (which could hold a secret)."""
    parts = []
    for err in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(p) for p in err.get("loc", ())) or "input"
        msg = str(err.get("msg", "invalid value"))
        parts.append(f"{loc}: {msg}")
    return PREFIX + "invalid arguments: " + "; ".join(parts)
