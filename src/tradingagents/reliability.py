"""Small, provider-independent reliability vocabulary and fallback recording port.

No calls, retries, CLI imports or raw exception payloads belong here. Labels passed
by callers are code-owned component/operation/target identifiers, never user data.
"""

from __future__ import annotations

import json
import re
import threading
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
    ("tradingagents.dataflows.vendors.alpha_vantage.common", "AlphaVantageAuthenticationError"): ErrorCategory.AUTHENTICATION,
    ("tradingagents.dataflows.vendors.alpha_vantage.common", "AlphaVantageRateLimitError"): ErrorCategory.RATE_LIMIT,
    ("tradingagents.dataflows.vendors.yahoo.common", "YahooRateLimitError"): ErrorCategory.RATE_LIMIT,
    ("yfinance.exceptions", "YFRateLimitError"): ErrorCategory.RATE_LIMIT,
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
    ("curl_cffi.requests.exceptions", ("Timeout",), ErrorCategory.TIMEOUT),
    ("curl_cffi.requests.exceptions", ("ConnectionError",), ErrorCategory.PROVIDER_UNAVAILABLE),
    ("httpx", ("TimeoutException",), ErrorCategory.TIMEOUT),
    ("httpx", ("NetworkError", "RemoteProtocolError"), ErrorCategory.PROVIDER_UNAVAILABLE),
    ("httpx2", ("TimeoutException",), ErrorCategory.TIMEOUT),
    ("httpx2", ("NetworkError", "RemoteProtocolError"), ErrorCategory.PROVIDER_UNAVAILABLE),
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
            if status is None and any(
                cls.__module__ == "google.genai.errors" and cls.__name__ == "APIError"
                for cls in type(exc).__mro__
            ):
                # The current Google SDK exposes HTTP status as code, unlike
                # google.api_core. Do not infer this from arbitrary exceptions.
                code = getattr(exc, "code", None)
                if type(code) is int:
                    status = code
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


# Only these existing data reads may initiate application retries. New methods
# must be explicitly reviewed rather than inheriting permission from the registry.
IDEMPOTENT_READS = frozenset({
    "get_stock_data", "get_indicators", "get_fundamentals", "get_balance_sheet",
    "get_cashflow", "get_income_statement", "get_news", "get_global_news",
    "get_insider_transactions", "get_macro_indicators", "get_prediction_markets",
})


def validate_retry_limit(value) -> int:
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("app_retry_max_attempts must be a non-negative integer")
    return value


@dataclass(frozen=True)
class RetryPermit:
    allowed: bool
    attempt: int | None
    reason: str


class RecoveryBudget:
    """One run's extra application calls; grants are consumed before calling."""

    def __init__(self, max_attempts=0):
        self._max = validate_retry_limit(max_attempts)
        self._used = 0
        self._exhausted = False
        self._lock = threading.Lock()

    def request_retry(self, *, component: str, operation: str, failure: FailureInfo) -> RetryPermit:
        with self._lock:
            if component != "data_router" or operation not in IDEMPOTENT_READS:
                return RetryPermit(False, None, "operation_not_allowed")
            if not failure.retryable or failure.category not in {
                ErrorCategory.TIMEOUT, ErrorCategory.RATE_LIMIT, ErrorCategory.PROVIDER_UNAVAILABLE,
            }:
                return RetryPermit(False, None, "not_retryable")
            if self._used >= self._max:
                self._exhausted = True
                return RetryPermit(False, None, "attempts_exhausted")
            self._used += 1
            return RetryPermit(True, self._used, "allowed")

    def snapshot(self) -> dict:
        with self._lock:
            return {"max_attempts": self._max, "attempts_used": self._used,
                    "attempts_exhausted": self._exhausted}


@dataclass(frozen=True)
class _RunReliability:
    budget: RecoveryBudget
    observer: Callable[[dict], None] | None


@dataclass
class RouterRead:
    operation: str
    internal_retry_owner: bool = False


_runtime: ContextVar[_RunReliability | None] = ContextVar("run_reliability", default=None)
_router_read: ContextVar[RouterRead | None] = ContextVar("router_read", default=None)


@contextmanager
def reliability_scope(budget: RecoveryBudget, observer=None) -> Iterator[None]:
    token = _runtime.set(_RunReliability(budget, observer))
    try:
        yield
    finally:
        _runtime.reset(token)


@contextmanager
def router_read_scope(operation: str) -> Iterator[RouterRead]:
    read = RouterRead(operation)
    token = _router_read.set(read)
    try:
        yield read
    finally:
        _router_read.reset(token)


def current_recovery_budget() -> RecoveryBudget | None:
    scope = _runtime.get()
    return scope.budget if scope is not None else None


def record_reliability(kind: str, **facts) -> None:
    """Internal port: callers pass safe identifiers/counts, never raw payloads."""
    scope = _runtime.get()
    if scope is not None and scope.observer is not None:
        with suppress(Exception):
            scope.observer({"kind": kind, **facts})


def safe_exception_type(value: object) -> str | None:
    """Return a bounded exception class identifier, omitting unsafe labels."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", value):
        return None
    if re.search(r"secret|password|authorization|bearer|api_?key|^(sk_|gh[pousr]_|github_pat_)", value, re.I):
        return None
    return value


def record_failure(failure: FailureInfo) -> None:
    facts = {"category": failure.category.value, "component": failure.component,
             "operation": failure.operation, "safe_message": failure.safe_message}
    if failure.category is ErrorCategory.UNKNOWN:
        exception_type = safe_exception_type(failure.exception_type)
        if exception_type is not None:
            facts["exception_type"] = exception_type
    record_reliability("failure", **facts)


def mark_internal_retry_owner() -> None:
    read = _router_read.get()
    if read is not None:
        read.internal_retry_owner = True


def request_scoped_retry(failure: FailureInfo) -> RetryPermit | None:
    """None preserves legacy behavior outside CLI; scope blocks bypass retries."""
    scope = _runtime.get()
    if scope is None:
        return None
    read = _router_read.get()
    operation = read.operation if read is not None else "bypass"
    permit = scope.budget.request_retry(component="data_router", operation=operation, failure=failure)
    return permit
