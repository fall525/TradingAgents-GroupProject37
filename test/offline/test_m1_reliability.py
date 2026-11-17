"""Approved M1-T01..T11: deterministic reliability and integration contracts."""

import inspect
import json
from contextlib import nullcontext
from contextvars import copy_context
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import openai
import pytest
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, ValidationError

from tradingagents import default_config
from tradingagents.agents.structured import (
    bind_structured,
    invoke_structured,
    invoke_structured_or_freetext,
)
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.llm_clients import factory
from tradingagents.reliability import (
    ErrorCategory,
    classify_error,
    fallback_recording_scope,
    record_fallback,
)

pytestmark = pytest.mark.unit


class Answer(BaseModel):
    value: int


def _validation_error():
    try:
        Answer(value="invalid")
    except ValidationError as exc:
        return exc
    raise AssertionError("fixture must be invalid")


def _http_error(cls, status):
    response = httpx.Response(status, request=httpx.Request("GET", "https://example.invalid"))
    return cls("Authorization: Bearer fake-secret; raw response", response=response, body={"key": "fake-secret"})


_RUNTIME_ERRORS = [
    TimeoutError("sk-fake-timeout"),
    openai.APITimeoutError(request=httpx.Request("GET", "https://example.invalid")),
    _http_error(openai.AuthenticationError, 401),
    _http_error(openai.RateLimitError, 429),
    ConnectionError("Authorization: Bearer fake-secret"),
    httpx.ConnectError("network"),
    VendorUnavailableError("provider failed"),
    RuntimeError("bad JSON; unsupported structured; timeout"),
    ValueError("bad JSON"),
    json.JSONDecodeError("invalid", "secret HTTP body", 0),
]


@pytest.mark.parametrize("error", _RUNTIME_ERRORS)
def test_t01_t02_t03_runtime_errors_preserve_identity_without_switch(error):
    structured = Mock()
    structured.invoke.side_effect = error
    plain = Mock()
    records = []
    with fallback_recording_scope(records.append), pytest.raises(type(error)) as caught:
        invoke_structured_or_freetext(structured, plain, "private prompt", str, "test")
    assert caught.value is error
    plain.invoke.assert_not_called()
    assert records == []


@pytest.mark.parametrize("error", [RuntimeError("unsupported"), AttributeError("binding bug"), ValueError("schema bug")])
def test_t03_unknown_binding_error_is_not_unsupported(error):
    llm = Mock()
    llm.with_structured_output.side_effect = error
    with pytest.raises(type(error)) as caught:
        bind_structured(llm, Answer, "test")
    assert caught.value is error
    llm.invoke.assert_not_called()


@pytest.mark.parametrize("llm", [SimpleNamespace(), Mock(with_structured_output=Mock(side_effect=NotImplementedError("private")))])
def test_t04_unsupported_binding_records_only_at_actual_switch(llm):
    records = []
    with fallback_recording_scope(records.append):
        structured = bind_structured(llm, Answer, "test")
        assert structured is None and records == []
        plain = Mock()
        plain.invoke.return_value.content = "text"
        assert invoke_structured_or_freetext(structured, plain, "private", str, "test") == "text"
    plain.invoke.assert_called_once_with("private")
    assert len(records) == 1
    assert records[0]["reason_category"] == "structured_unsupported"
    assert records[0]["guarantee_degraded"] is True
    assert "private" not in str(records)


@pytest.mark.parametrize("error", [None, _validation_error(), OutputParserException("raw-secret")])
def test_t05_explicit_parse_failure_or_empty_result_switches_once(error, caplog):
    structured, plain, records = Mock(), Mock(), []
    structured.invoke.return_value = None
    structured.invoke.side_effect = error
    plain.invoke.return_value.content = "text"
    with fallback_recording_scope(records.append):
        assert invoke_structured_or_freetext(structured, plain, "private", str, "test") == "text"
    assert len(records) == 1 and records[0]["reason_category"] == "schema_parse"
    plain.invoke.assert_called_once()
    assert "raw-secret" not in caplog.text


def test_t06_valid_result_uses_renderer_without_recording():
    value = Answer(value=7)
    structured, plain, render, records = Mock(), Mock(), Mock(return_value="rendered"), []
    structured.invoke.return_value = value
    with fallback_recording_scope(records.append):
        assert invoke_structured(structured, "prompt", "test") is value
        assert invoke_structured_or_freetext(structured, plain, "prompt", render, "test") == "rendered"
    render.assert_called_once_with(value)
    plain.invoke.assert_not_called()
    assert records == []


@pytest.mark.parametrize("recorder", [None, Mock(side_effect=OSError("private recorder failure"))])
def test_t07_absent_or_broken_recorder_preserves_result_and_exception(recorder):
    plain = Mock()
    plain.invoke.return_value.content = "text"
    with fallback_recording_scope(recorder):
        assert invoke_structured_or_freetext(None, plain, "prompt", str, "test") == "text"
        error = TimeoutError("private free text failure")
        plain.invoke.side_effect = error
        with pytest.raises(TimeoutError) as caught:
            invoke_structured_or_freetext(None, plain, "prompt", str, "test")
        assert caught.value is error


def _record():
    record_fallback(component="test", operation="switch", from_target="structured", to_target="free_text",
                    reason_category=ErrorCategory.SCHEMA_PARSE)


def test_t07_scope_restores_parent_on_failure_and_isolates_contexts():
    outer, inner = [], []
    with fallback_recording_scope(outer.append):
        _record()
        with pytest.raises(RuntimeError), fallback_recording_scope(inner.append):
            _record()
            raise RuntimeError("stop")
        _record()
    _record()
    assert len(outer) == 2 and len(inner) == 1
    with pytest.raises(TypeError):
        outer[0]["component"] = "changed"

    # Separate run contexts without creating sockets (Windows asyncio's
    # self-pipe would correctly be rejected by the suite's network guard).
    first, second = copy_context(), copy_context()
    scopes = [first.run(fallback_recording_scope, outer.append),
              second.run(fallback_recording_scope, inner.append)]
    first.run(scopes[0].__enter__)
    second.run(scopes[1].__enter__)
    try:
        first.run(_record)
        second.run(_record)
    finally:
        first.run(scopes[0].__exit__, None, None, None)
        second.run(scopes[1].__exit__, None, None, None)
    assert len(outer) == 3 and len(inner) == 2


@pytest.mark.parametrize("error,category", [
    (NoMarketDataError("fake"), ErrorCategory.NO_DATA),
    (VendorUnavailableError("fake"), ErrorCategory.PROVIDER_UNAVAILABLE),
    (PermissionError("fake"), ErrorCategory.SECURITY),
    (FileNotFoundError("fake"), ErrorCategory.PERSISTENCE),
    (_validation_error(), ErrorCategory.SCHEMA_PARSE),
    (httpx.ReadTimeout("fake"), ErrorCategory.TIMEOUT),
    (_http_error(openai.AuthenticationError, 401), ErrorCategory.AUTHENTICATION),
    (_http_error(openai.RateLimitError, 429), ErrorCategory.RATE_LIMIT),
    (ValueError("fake"), ErrorCategory.INVALID_INPUT),
    (RuntimeError("timeout unsupported bad JSON"), ErrorCategory.UNKNOWN),
    (json.JSONDecodeError("invalid", "secret HTTP body", 0), ErrorCategory.UNKNOWN),
])
def test_t08_classification_and_safe_summary(error, category):
    failure = classify_error(error, component="test", operation="invoke_structured")
    assert failure.category == category
    assert "fake" not in failure.safe_message and "Authorization" not in failure.safe_message
    if category in {ErrorCategory.UNKNOWN, ErrorCategory.AUTHENTICATION, ErrorCategory.SECURITY, ErrorCategory.INVALID_INPUT}:
        assert not failure.retryable and not failure.fallback_eligible
    with pytest.raises(FrozenInstanceError):
        failure.retryable = True


def test_t08_unknown_error_payload_is_never_copied():
    failure = classify_error(RuntimeError("sk-secret Authorization: Bearer secret full raw response"),
                             component="test", operation="invoke_structured")
    assert failure.category == ErrorCategory.UNKNOWN
    assert all(s not in repr(failure) for s in ("sk-secret", "Bearer", "raw response"))


def test_t09_default_and_fractional_env_override(monkeypatch):
    monkeypatch.delenv("TRADINGAGENTS_LLM_TIMEOUT_SECONDS", raising=False)
    assert default_config.build_default_config()["llm_timeout_seconds"] == 180
    monkeypatch.setenv("TRADINGAGENTS_LLM_TIMEOUT_SECONDS", "12.5")
    assert default_config.build_default_config()["llm_timeout_seconds"] == 12.5


@pytest.mark.parametrize("bad", [0, -1, True, None, "", "wrong", "nan", "inf", float("-inf")])
def test_t09_invalid_explicit_timeout_is_rejected(bad):
    with pytest.raises(ValueError, match="finite positive"):
        factory.build_llm_kwargs({"llm_provider": "google", "llm_timeout_seconds": bad})


@pytest.mark.parametrize("bad", ["0", "-1", "nan", "inf", "wrong"])
def test_t09_invalid_env_timeout_is_rejected(monkeypatch, bad):
    monkeypatch.setenv("TRADINGAGENTS_LLM_TIMEOUT_SECONDS", bad)
    with pytest.raises(ValueError, match="TRADINGAGENTS_LLM_TIMEOUT_SECONDS"):
        default_config.build_default_config()


@pytest.mark.parametrize("provider,module_name,class_name", [
    ("openai", "openai_client", "NormalizedChatOpenAI"),
    ("openai_compatible", "openai_client", "NormalizedChatOpenAI"),
    ("google", "google_client", "NormalizedChatGoogleGenerativeAI"),
    ("anthropic", "anthropic_client", "NormalizedChatAnthropic"),
    ("azure", "azure_client", "NormalizedAzureChatOpenAI"),
])
def test_t10_actual_adapters_forward_timeout_to_fake_chat_constructor(monkeypatch, provider, module_name, class_name):
    from importlib import import_module
    module = import_module("tradingagents.llm_clients." + module_name)
    chat = Mock()
    monkeypatch.setattr(module, class_name, chat)
    if module_name == "openai_client":
        spec = module.OPENAI_COMPATIBLE_PROVIDERS[provider]
        monkeypatch.setitem(module.OPENAI_COMPATIBLE_PROVIDERS, provider, replace(spec, chat_class=chat))
    config = {"llm_provider": provider, "llm_timeout_seconds": 12.5, "llm_max_retries": 0}
    with pytest.warns(RuntimeWarning, match="known model") if provider in {"openai", "google", "anthropic"} else nullcontext():
        factory.create_llm_client(provider, "test-model", base_url="https://example.invalid/v1",
                                  **factory.build_llm_kwargs(config)).get_llm()
    assert chat.call_args.kwargs["timeout"] == 12.5
    assert chat.call_args.kwargs["max_retries"] == 0
    assert factory.get_timeout_status(config)["status"] == "configured"


def test_t10_unsupported_provider_never_claims_enforcement():
    config = {"llm_provider": "bedrock", "llm_timeout_seconds": 180}
    assert factory.get_timeout_status(config) == {
        "status": "not_available", "requested_seconds": 180, "effective_seconds": None}
    with pytest.warns(RuntimeWarning, match="not_available"):
        assert "timeout" not in factory.build_llm_kwargs(config)


def test_t10_tiers_use_their_effective_provider(monkeypatch):
    made = []
    monkeypatch.setattr(factory, "create_llm_client", lambda **kw: made.append(kw))
    config = {"llm_provider": "openai", "deep_think_provider": "google", "deep_think_llm": "test-model",
              "quick_think_llm": "test-model", "llm_timeout_seconds": 31}
    factory.create_tier_client(config, "deep")
    factory.create_tier_client(config, "quick")
    assert [(c["provider"], c["timeout"]) for c in made] == [("google", 31), ("openai", 31)]


def test_t11_public_signatures_are_unchanged():
    assert list(inspect.signature(bind_structured).parameters) == ["llm", "schema", "agent_name"]
    assert list(inspect.signature(invoke_structured).parameters) == ["structured_llm", "prompt", "agent_name"]
    assert list(inspect.signature(invoke_structured_or_freetext).parameters) == [
        "structured_llm", "plain_llm", "prompt", "render", "agent_name"]


@pytest.mark.parametrize("stage", ["S1", "S2", "S3", "S4"])
def test_t11_real_callers_propagate_timeout_without_plain_call(monkeypatch, stage):
    from test.offline.test_memory_log import _make_pm_state
    from test.offline.test_structured_agents import (
        _make_rm_state,
        _make_sentiment_state,
        _make_trader_state,
    )
    from tradingagents.agents.analysts import sentiment_analyst as sentiment
    from tradingagents.agents.managers.portfolio_manager import create_portfolio_manager
    from tradingagents.agents.managers.research_manager import create_research_manager
    from tradingagents.agents.trader.trader import create_trader

    monkeypatch.setattr(sentiment, "fetch_stocktwits_messages", lambda *a, **k: "st")
    monkeypatch.setattr(sentiment, "fetch_reddit_posts", lambda *a, **k: "rd")
    monkeypatch.setattr(sentiment.get_news, "func", lambda *a, **k: "news")
    build, state = {
        "S1": (sentiment.create_sentiment_analyst, _make_sentiment_state),
        "S2": (create_research_manager, _make_rm_state),
        "S3": (create_trader, _make_trader_state),
        "S4": (create_portfolio_manager, _make_pm_state),
    }[stage]
    llm = Mock()
    error = TimeoutError("private timeout")
    llm.with_structured_output.return_value.invoke.side_effect = error
    records = []
    with fallback_recording_scope(records.append), pytest.raises(TimeoutError) as caught:
        build(llm)(state())
    assert caught.value is error
    llm.invoke.assert_not_called()
    assert records == []


@pytest.mark.parametrize("stage", ["S1", "S2", "S3", "S4"])
def test_t11_real_callers_keep_one_owner_for_fallback(monkeypatch, stage):
    from test.offline.test_memory_log import _make_pm_state
    from test.offline.test_structured_agents import (
        _make_rm_state,
        _make_sentiment_state,
        _make_trader_state,
    )
    from tradingagents.agents.analysts import sentiment_analyst as sentiment
    from tradingagents.agents.managers.portfolio_manager import create_portfolio_manager
    from tradingagents.agents.managers.research_manager import create_research_manager
    from tradingagents.agents.trader.trader import create_trader

    monkeypatch.setattr(sentiment, "fetch_stocktwits_messages", lambda *a, **k: "st")
    monkeypatch.setattr(sentiment, "fetch_reddit_posts", lambda *a, **k: "rd")
    monkeypatch.setattr(sentiment.get_news, "func", lambda *a, **k: "news")
    build, state, field = {
        "S1": (sentiment.create_sentiment_analyst, _make_sentiment_state, "sentiment_report"),
        "S2": (create_research_manager, _make_rm_state, "investment_plan"),
        "S3": (create_trader, _make_trader_state, "trader_investment_plan"),
        "S4": (create_portfolio_manager, _make_pm_state, "final_trade_decision"),
    }[stage]
    llm, records = Mock(), []
    llm.with_structured_output.side_effect = NotImplementedError("unsupported")
    llm.invoke.return_value.content = "**Rating**: Hold"
    with fallback_recording_scope(records.append):
        result = build(llm)(state())
    assert result[field] == "**Rating**: Hold"
    llm.invoke.assert_called_once()
    # S4 owns its local recording point. The low-level invoke_structured must
    # not record on behalf of that caller, so this remains one event.
    assert len(records) == 1
    assert records[0]["reason_category"] == "structured_unsupported"
    assert records[0]["guarantee_degraded"] is True


@pytest.mark.parametrize("base_url,model,endpoint", [
    ("https://example.invalid/v1", "gpt-4.1", "/v1/chat/completions"),
    ("https://api.openai.com/v1", "gpt-6-sol", "/v1/responses"),
])
def test_p0_corrupt_provider_http_json_propagates_without_fallback(monkeypatch, base_url, model, endpoint):
    requests, decode_errors, records = [], [], []
    response_json = httpx.Response.json

    def observe_json(response, **kwargs):
        try:
            return response_json(response, **kwargs)
        except json.JSONDecodeError as exc:
            decode_errors.append(exc)
            raise

    def corrupt_response(request):
        assert request.url.path == endpoint
        requests.append(request)
        return httpx.Response(200, headers={"content-type": "application/json"},
                              content=b'{"broken":')

    # Only observe the real HTTP JSON parser; the exception comes from the
    # malformed transport response, not a fake structured LLM exception.
    monkeypatch.setattr(httpx.Response, "json", observe_json)
    with httpx.Client(transport=httpx.MockTransport(corrupt_response)) as http_client:
        llm = factory.create_llm_client(
            "openai", model, base_url=base_url, api_key="sk-offline-p0",
            http_client=http_client, max_retries=0,
        ).get_llm()
        structured = bind_structured(llm, Answer, "test")
        assert structured is not None
        plain = Mock()
        with fallback_recording_scope(records.append), pytest.raises(json.JSONDecodeError) as caught:
            invoke_structured_or_freetext(structured, plain, "Return a value.", str, "test")

    # SDK/LangChain may inspect the same response more than once; only the
    # original propagated exception and HTTP request count are contractual.
    assert decode_errors
    assert caught.value is decode_errors[0]
    assert len(requests) == 1 and requests[0].url.path == endpoint
    plain.invoke.assert_not_called()
    assert records == []
    failure = classify_error(caught.value, component="test", operation="invoke_structured")
    assert failure.category == ErrorCategory.UNKNOWN
    assert not failure.retryable and not failure.fallback_eligible
