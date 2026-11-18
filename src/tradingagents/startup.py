"""Inspect local model configuration without constructing clients or sending requests."""

from __future__ import annotations

import os
import platform
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from tradingagents.llm_clients.api_key_env import get_api_key_env


@dataclass(frozen=True)
class StartupTier:
    name: str
    provider: str
    model: str
    endpoint: str
    credential: str


@dataclass(frozen=True)
class StartupReport:
    python: str
    offline: bool
    tiers: tuple[StartupTier, ...]
    issues: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not self.issues


def _display(value, secrets) -> str:
    """Only show bounded identifiers, with credential values removed first."""
    if not isinstance(value, str):
        return "<invalid>"
    if any(secret and secret in value for secret in secrets):
        return "<redacted>"
    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", value):
        return "<invalid>"
    return value


def _endpoint_valid(value) -> bool:
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"https", "http"} and bool(parsed.hostname) and parsed.port != 0
    except ValueError:
        return False


def inspect_startup(
    config: Mapping | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    offline: bool = False,
) -> StartupReport:
    """Check local requirements only. Success does not validate an API account.

    Tier provider and endpoint precedence follows create_tier_client. Existing
    registry entries determine hosted keys and key-optional local adapters.
    """
    env = os.environ if environ is None else environ
    if config is None:
        from tradingagents.default_config import build_default_config

        try:
            config = build_default_config()
        except (TypeError, ValueError):
            return StartupReport(platform.python_version(), offline, (),
                                 ("Invalid environment settings. Check the .env configuration.",))
    if not isinstance(config, Mapping):
        return StartupReport(platform.python_version(), offline, (),
                             ("Configuration must be a mapping.",))

    from tradingagents.llm_clients.openai_client import OPENAI_COMPATIBLE_PROVIDERS

    secrets = tuple(value for name, value in env.items()
                    if isinstance(value, str) and value and
                    any(part in name.upper() for part in ("KEY", "TOKEN", "PASSWORD", "SECRET")))
    known = set(OPENAI_COMPATIBLE_PROVIDERS) | {"google", "anthropic", "azure", "bedrock"}
    base_provider = config.get("llm_provider")
    base_normal = base_provider.lower() if isinstance(base_provider, str) else None
    issues = []
    tiers = []
    for tier in ("deep", "quick"):
        provider = config.get(f"{tier}_think_provider") or base_provider
        provider = provider.lower() if isinstance(provider, str) else None
        model = config.get(f"{tier}_think_llm")
        if provider not in known:
            issues.append(f"{tier}: choose a supported provider.")
        if not isinstance(model, str) or not model.strip():
            issues.append(f"{tier}: set a nonempty model identifier.")

        endpoint = config.get(f"{tier}_think_backend_url")
        if not endpoint and provider == base_normal:
            endpoint = config.get("backend_url")
        spec = OPENAI_COMPATIBLE_PROVIDERS.get(provider)
        if not endpoint and spec is not None and spec.base_url_env:
            endpoint = env.get(spec.base_url_env)
        if provider == "azure":
            endpoint_description = "AZURE_OPENAI_ENDPOINT configured" if env.get("AZURE_OPENAI_ENDPOINT") else "required endpoint missing"
            if env.get("AZURE_OPENAI_ENDPOINT") and not _endpoint_valid(env["AZURE_OPENAI_ENDPOINT"]):
                issues.append(f"{tier}: configure a valid AZURE_OPENAI_ENDPOINT.")
        elif provider == "bedrock":
            endpoint_description = "provider SDK regional endpoint"
        elif endpoint:
            if not _endpoint_valid(endpoint):
                issues.append(f"{tier}: configure a valid endpoint.")
            endpoint_description = "custom endpoint configured"
        elif spec is not None and spec.require_base_url:
            issues.append(f"{tier}: set TRADINGAGENTS_{tier.upper()}_THINK_BACKEND_URL or the matching base endpoint.")
            endpoint_description = "required endpoint missing"
        elif spec is not None and spec.base_url:
            endpoint_description = spec.base_url
        else:
            endpoint_description = "provider SDK default"

        key_name = get_api_key_env(provider) if provider else None
        optional_key = spec is not None and spec.key_optional
        key = env.get(key_name) if key_name else None
        if key_name and not optional_key:
            present = isinstance(key, str) and bool(key.strip())
            credential = f"{key_name}: {'set' if present else 'missing'}"
            if not present and not offline:
                issues.append(f"{tier}: set {key_name} in the local .env or process environment.")
        elif optional_key:
            credential = "optional local or relay key"
        else:
            credential = "provider-managed credentials"
        if provider == "azure":
            for name in ("AZURE_OPENAI_ENDPOINT", "OPENAI_API_VERSION"):
                if not isinstance(env.get(name), str) or not env[name].strip():
                    issues.append(f"{tier}: set {name} for the Azure adapter.")
        tiers.append(StartupTier(tier, provider if provider in known else "<unsupported>",
                                 _display(model, secrets), endpoint_description, credential))
    return StartupReport(platform.python_version(), offline, tuple(tiers), tuple(issues))


def format_startup_report(report: StartupReport) -> str:
    lines = [f"Python {report.python}",
             "Offline prerequisites only" if report.offline else "Local live-run prerequisites"]
    for tier in report.tiers:
        lines.append(f"{tier.name}: provider={tier.provider}, model={tier.model}")
        lines.append(f"  endpoint: {tier.endpoint}")
        lines.append(f"  credential: {tier.credential}")
    lines.extend(f"ERROR: {issue}" for issue in report.issues)
    lines.append("No provider requests were sent. Credentials, model access and network service were not verified.")
    if report.ready:
        lines.append("Local configuration check passed.")
    else:
        lines.append("For DeepSeek, copy .env.deepseek.example to a new .env and fill the local key.")
    return "\n".join(lines)
