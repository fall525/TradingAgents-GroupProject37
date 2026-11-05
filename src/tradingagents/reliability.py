"""Small, provider-independent reliability vocabulary and fallback recording port.

No calls, retries, CLI imports or raw exception payloads belong here. Labels passed
by callers are code-owned component/operation/target identifiers, never user data.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType


class ErrorCategory(str, Enum):  # noqa: UP042 - v2.0 public contract uses str + Enum
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    AUTHENTICATION = "authentication"
    INVALID_INPUT = "invalid_input"
    NO_DATA = "no_data"
    STRUCTURED_UNSUPPORTED = "structured_unsupported"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    SCHEMA_PARSE = "schema_parse"
    PERSISTENCE = "persistence"
    SECURITY = "security"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FailureInfo:
    category: ErrorCategory
    component: str
    operation: str
    retryable: bool
    fallback_eligible: bool
    safe_message: str
    exception_type: str


# Qualified MRO identities avoid optional SDK imports and message-based guesses.
# Subclasses of these known exceptions keep their parent's semantics.
_KNOWN_TYPES = {
    ("tradingagents.dataflows.errors", "NoMarketDataError"): ErrorCategory.NO_DATA,
    ("tradingagents.dataflows.errors", "VendorUnavailableError"): ErrorCategory.PROVIDER_UNAVAILABLE,
    ("tradingagents.dataflows.errors", "VendorNotConfiguredError"): ErrorCategory.INVALID_INPUT,
    ("pydantic_core._pydantic_core", "ValidationError"): ErrorCategory.SCHEMA_PARSE,
    ("pydantic.error_wrappers", "ValidationError"): ErrorCategory.SCHEMA_PARSE,
    ("langchain_core.exceptions", "OutputParserException"): ErrorCategory.SCHEMA_PARSE,
}
for _module in ("openai", "anthropic"):
    for _name, _category in {
        "APITimeoutError": ErrorCategory.TIMEOUT,
        "APIConnectionError": ErrorCategory.PROVIDER_UNAVAILABLE,
        "AuthenticationError": ErrorCategory.AUTHENTICATION,
        "PermissionDeniedError": ErrorCategory.AUTHENTICATION,
        "RateLimitError": ErrorCategory.RATE_LIMIT,
        "BadRequestError": ErrorCategory.INVALID_INPUT,
        "NotFoundError": ErrorCategory.INVALID_INPUT,
        "UnprocessableEntityError": ErrorCategory.INVALID_INPUT,
        "InternalServerError": ErrorCategory.PROVIDER_UNAVAILABLE,
    }.items():
        _KNOWN_TYPES[(_module, _name)] = _category
for _module, _names, _category in (
    ("httpx", ("TimeoutException",), ErrorCategory.TIMEOUT),
    ("httpx", ("NetworkError", "RemoteProtocolError"), ErrorCategory.PROVIDER_UNAVAILABLE),
    ("requests.exceptions", ("Timeout",), ErrorCategory.TIMEOUT),
    ("requests.exceptions", ("ConnectionError",), ErrorCategory.PROVIDER_UNAVAILABLE),
    ("google.api_core.exceptions", ("DeadlineExceeded",), ErrorCategory.TIMEOUT),
    ("google.api_core.exceptions", ("TooManyRequests", "ResourceExhausted"), ErrorCategory.RATE_LIMIT),
    ("google.api_core.exceptions", ("Unauthenticated", "Unauthorized", "Forbidden", "PermissionDenied"), ErrorCategory.AUTHENTICATION),
    ("google.api_core.exceptions", ("ServiceUnavailable", "InternalServerError"), ErrorCategory.PROVIDER_UNAVAILABLE),
):
    for _name in _names:
        _KNOWN_TYPES[(_module, _name)] = _category

_SAFE_MESSAGES = {
    ErrorCategory.TIMEOUT: "The request timed out.",
    ErrorCategory.RATE_LIMIT: "The provider rate limit was reached.",
    ErrorCategory.AUTHENTICATION: "Provider authentication or authorization failed.",
    ErrorCategory.INVALID_INPUT: "Input or configuration is invalid.",
    ErrorCategory.NO_DATA: "No usable data was returned.",
    ErrorCategory.STRUCTURED_UNSUPPORTED: "Structured output is not supported.",
    ErrorCategory.PROVIDER_UNAVAILABLE: "The provider could not serve the request.",
    ErrorCategory.SCHEMA_PARSE: "Structured output could not be parsed or validated.",
    ErrorCategory.PERSISTENCE: "A persistence operation failed.",
    ErrorCategory.SECURITY: "A security constraint prevented the operation.",
    ErrorCategory.UNKNOWN: "An unclassified runtime error occurred.",
}


def classify_error(exc: BaseException, *, component: str, operation: str) -> FailureInfo:
    """Classify without examining message/body text, executing recovery or wrapping exc."""
    category = ErrorCategory.UNKNOWN
    for cls in type(exc).__mro__:
        known = _KNOWN_TYPES.get((cls.__module__, cls.__name__))
        if known is not None:
            category = known
            break
    else:
        if isinstance(exc, TimeoutError):
            category = ErrorCategory.TIMEOUT
        elif isinstance(exc, ConnectionError):
            category = ErrorCategory.PROVIDER_UNAVAILABLE
        elif isinstance(exc, PermissionError):
            category = ErrorCategory.SECURITY
        elif isinstance(exc, json.JSONDecodeError):
            # This may be a corrupt provider HTTP body, not model output.
            # Without explicit output-parser context, do not authorize fallback.
            category = ErrorCategory.UNKNOWN
        elif isinstance(exc, NotImplementedError) and operation == "bind_structured":
            category = ErrorCategory.STRUCTURED_UNSUPPORTED
        elif isinstance(exc, (ValueError, TypeError)):
            category = ErrorCategory.INVALID_INPUT
        elif isinstance(exc, (FileNotFoundError, FileExistsError, IsADirectoryError, NotADirectoryError)):
            category = ErrorCategory.PERSISTENCE
        else:
            # HTTP status is a stable attribute; never inspect the raw body.
            status = getattr(exc, "status_code", None)
            if status is None:
                status = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(status, int):
                if status in (401, 403):
                    category = ErrorCategory.AUTHENTICATION
                elif status in (408, 504):
                    category = ErrorCategory.TIMEOUT
                elif status == 429:
                    category = ErrorCategory.RATE_LIMIT
                elif 500 <= status < 600:
                    category = ErrorCategory.PROVIDER_UNAVAILABLE
                elif status in (400, 404, 422):
                    category = ErrorCategory.INVALID_INPUT
    return FailureInfo(
        category=category,
        component=component,
        operation=operation,
        retryable=category in {ErrorCategory.TIMEOUT, ErrorCategory.RATE_LIMIT, ErrorCategory.PROVIDER_UNAVAILABLE},
        fallback_eligible=category in {ErrorCategory.NO_DATA, ErrorCategory.STRUCTURED_UNSUPPORTED, ErrorCategory.SCHEMA_PARSE},
        safe_message=_SAFE_MESSAGES[category],
        exception_type=type(exc).__name__,
    )


FallbackRecorder = Callable[[Mapping[str, str | bool]], None]
_fallback_recorder: ContextVar[FallbackRecorder | None] = ContextVar("fallback_recorder", default=None)


@contextmanager
def fallback_recording_scope(recorder: FallbackRecorder | None) -> Iterator[None]:
    """Attach one recorder to this execution context; nesting restores its parent.

    LangGraph propagates context to its tasks. Unrelated manually-created threads
    must explicitly copy context. M2 may attach its collector here without a CLI
    dependency in core. This port neither stores nor writes records itself.
    """
    token = _fallback_recorder.set(recorder)
    try:
        yield
    finally:
        _fallback_recorder.reset(token)


def record_fallback(
    *,
    component: str,
    operation: str,
    from_target: str,
    to_target: str,
    reason_category: ErrorCategory,
    guarantee_degraded: bool = False,
) -> None:
    """Best-effort record of one actual switch, immediately before its target call.

    Callers own the single switch point; this is not a global deduplication engine.
    Recorder exceptions never change the business result or expose their payload.
    """
    recorder = _fallback_recorder.get()
    if recorder is None:
        return
    with suppress(Exception):
        recorder(MappingProxyType({
            "component": component,
            "operation": operation,
            "from_target": from_target,
            "to_target": to_target,
            "reason_category": reason_category.value,
            "guarantee_degraded": guarantee_degraded,
        }))
