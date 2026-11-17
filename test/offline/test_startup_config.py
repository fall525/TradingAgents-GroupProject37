"""Local startup checks stay separate from real provider access."""

import importlib.util
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tradingagents.startup import format_startup_report, inspect_startup

ROOT = Path(__file__).resolve().parents[2]


def config(**updates):
    return {"llm_provider": "deepseek", "deep_think_llm": "deepseek-flash",
            "quick_think_llm": "deepseek-flash", "backend_url": None, **updates}


def test_main_import_does_not_import_cli_or_start_a_graph(monkeypatch):
    import builtins

    original = builtins.__import__

    def prohibit(name, *args, **kwargs):
        if name.startswith(("cli", "tradingagents", "dotenv")):
            raise AssertionError("The entry-point import performed startup work")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", prohibit)
    spec = importlib.util.spec_from_file_location("entry_import_probe", ROOT / "src/main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.main)


def test_missing_hosted_key_is_an_actionable_local_failure():
    report = inspect_startup(config(), environ={})
    text = format_startup_report(report)
    assert not report.ready
    assert "DEEPSEEK_API_KEY: missing" in text
    assert ".env.deepseek.example" in text
    assert "No provider requests were sent" in text
    assert "OPENAI_API_KEY" not in text


def test_both_deepseek_tiers_use_one_local_key_without_client_construction(monkeypatch):
    import tradingagents.llm_clients.factory as factory

    def prohibit(*args, **kwargs):
        raise AssertionError("A local check constructed a model client")

    monkeypatch.setattr(factory, "create_tier_client", prohibit)
    monkeypatch.setattr(factory, "create_llm_client", prohibit)
    token = "fixture-private-token"
    report = inspect_startup(config(), environ={"DEEPSEEK_API_KEY": token})
    text = format_startup_report(report)
    assert report.ready
    assert len(report.tiers) == 2
    assert all(t.provider == "deepseek" for t in report.tiers)
    assert all(t.endpoint == "https://api.deepseek.com" for t in report.tiers)
    assert token not in text
    assert "not verified" in text


def test_overridden_quick_provider_requires_its_own_key():
    report = inspect_startup(config(quick_think_provider="openai", quick_think_llm="fixture-model"),
                             environ={"DEEPSEEK_API_KEY": "fixture-private-token"})
    assert not report.ready
    assert any("quick: set OPENAI_API_KEY" in issue for issue in report.issues)
    ready = inspect_startup(config(quick_think_provider="openai", quick_think_llm="fixture-model"),
                            environ={"DEEPSEEK_API_KEY": "fixture-private-token", "OPENAI_API_KEY": "other-private-token"})
    assert ready.ready


@pytest.mark.parametrize("value", ["", "   ", None, 7])
def test_empty_or_invalid_key_does_not_pass(value):
    assert not inspect_startup(config(), environ={"DEEPSEEK_API_KEY": value}).ready


def test_offline_check_is_explicit_and_does_not_require_keys():
    report = inspect_startup(config(), environ={}, offline=True)
    text = format_startup_report(report)
    assert report.ready
    assert "Offline prerequisites only" in text
    assert "DEEPSEEK_API_KEY: missing" in text
    assert "network service were not verified" in text


@pytest.mark.parametrize("field", ["deep_think_llm", "quick_think_llm", "llm_provider", "backend_url"])
def test_secret_like_configuration_values_are_not_echoed(field):
    token = "fixture-private-token"
    report = inspect_startup(config(**{field: token}), environ={"DEEPSEEK_API_KEY": token})
    assert token not in format_startup_report(report)
    assert token not in repr(report)


def test_endpoint_precedence_matches_the_tier_factory():
    values = config(backend_url="https://base.example.invalid/v1", quick_think_provider="ollama")
    report = inspect_startup(values, environ={"DEEPSEEK_API_KEY": "fixture-private-token",
                                             "OLLAMA_BASE_URL": "http://local.example.invalid/v1"})
    assert report.ready
    assert report.tiers[0].endpoint == "custom endpoint configured"
    assert report.tiers[1].endpoint == "custom endpoint configured"
    values["quick_think_backend_url"] = "http://tier.example.invalid/v1"
    assert inspect_startup(values, environ={"DEEPSEEK_API_KEY": "fixture-private-token"}).ready


def test_generic_local_endpoint_requires_a_base_url_even_offline():
    values = config(llm_provider="openai_compatible")
    assert not inspect_startup(values, environ={}, offline=True).ready
    assert inspect_startup({**values, "backend_url": "http://localhost:1234/v1"}, environ={}).ready


@pytest.mark.parametrize("endpoint", ["https://", "not-a-url", "https://host.invalid:wrong", "https://host.invalid/path with spaces", 9])
def test_malformed_custom_endpoint_is_rejected_without_its_value(endpoint):
    report = inspect_startup(config(backend_url=endpoint), environ={"DEEPSEEK_API_KEY": "fixture-private-token"})
    assert not report.ready
    assert any("valid endpoint" in issue for issue in report.issues)
    assert str(endpoint) not in format_startup_report(report)


def test_azure_uses_its_environment_endpoint_not_the_common_url():
    values = config(llm_provider="azure", backend_url="not-used")
    env = {"AZURE_OPENAI_API_KEY": "fixture-private-token", "OPENAI_API_VERSION": "fixture-api-version",
           "AZURE_OPENAI_ENDPOINT": "https://deployment.example.invalid"}
    report = inspect_startup(values, environ=env)
    assert report.ready
    assert all(t.endpoint == "AZURE_OPENAI_ENDPOINT configured" for t in report.tiers)
    env.pop("AZURE_OPENAI_ENDPOINT")
    assert not inspect_startup(values, environ=env).ready


def test_bedrock_reports_the_managed_regional_endpoint():
    report = inspect_startup(config(llm_provider="bedrock", backend_url="not-used"), environ={})
    assert report.ready
    assert all(t.endpoint == "provider SDK regional endpoint" for t in report.tiers)
    assert "not verified" in format_startup_report(report)


def test_malformed_configuration_does_not_print_values():
    report = inspect_startup(config(llm_provider=["private-token"], quick_think_llm=None), environ={})
    text = format_startup_report(report)
    assert not report.ready
    assert "private-token" not in text


def test_environment_overlay_and_cli_exit_codes(monkeypatch):
    from cli.main import app

    monkeypatch.setenv("TRADINGAGENTS_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("TRADINGAGENTS_DEEP_THINK_LLM", "deepseek-flash")
    monkeypatch.setenv("TRADINGAGENTS_QUICK_THINK_LLM", "deepseek-flash")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "DEEPSEEK_API_KEY: missing" in result.output
    offline = CliRunner().invoke(app, ["doctor", "--offline"])
    assert offline.exit_code == 0
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture-private-token")
    ready = CliRunner().invoke(app, ["doctor"])
    assert ready.exit_code == 0
    assert "fixture-private-token" not in ready.output


def test_invalid_environment_setting_is_reported_without_its_value(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_MAX_RISK_ROUNDS", "private-invalid-value")
    report = inspect_startup(environ={})
    assert not report.ready
    assert "private-invalid-value" not in format_startup_report(report)
