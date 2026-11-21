"""Minimal CLI audit: safe facts, one run scope, and atomic JSON/Markdown files."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from contextlib import ExitStack
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from tradingagents import default_config
from tradingagents.agents.rating import RATING_REVIEW, RATINGS_5_TIER, run_rating
from tradingagents.baseline import _DIGEST_RECIPE, _entry_bodies, decision_body, decision_digest
from tradingagents.dataflows.symbols import safe_ticker_component
from tradingagents.llm_clients.factory import get_timeout_status, tier_provider
from tradingagents.reliability import (
    IDEMPOTENT_READS,
    ErrorCategory,
    RecoveryBudget,
    classify_error,
    fallback_recording_scope,
    reliability_scope,
    safe_exception_type,
)

_PORTFOLIO_APPROVAL_STATUSES = ("approved", "review_required", "blocked")


def public_label(value):
    """Accept code identifiers, not endpoints, arbitrary bodies or credentials."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_. /:,+^-]{1,160}", value):
        return "not_available"
    if re.search(r"sk-|secret|password|authorization|bearer|api.?key|://|https?:|^/|^~|\\|^[A-Za-z]:/|@", value, re.I):
        return "not_available"
    return value


def classify_outcome(final_state):
    if not isinstance(final_state, dict) or not isinstance(final_state.get("final_trade_decision"), str):
        return "failed"
    if not final_state["final_trade_decision"].strip():
        return "failed"
    rating = run_rating(final_state)
    if rating in RATINGS_5_TIER:
        return "success"
    return "review_required" if rating == RATING_REVIEW else "failed"


def _config_summary(config):
    result = {}
    for key in ("llm_provider", "quick_think_llm", "deep_think_llm", "output_language"):
        result[key] = public_label(config.get(key))
    for tier in ("quick", "deep"):
        provider = tier_provider(config, tier) if config.get("llm_provider") else "unknown"
        result[f"{tier}_think_provider"] = public_label(provider)
        result[f"{tier}_timeout"] = get_timeout_status({**config, "llm_provider": provider})
    for key in ("max_debate_rounds", "max_risk_discuss_rounds", "llm_max_retries", "llm_timeout_seconds",
                "app_retry_max_attempts", "checkpoint_enabled"):
        value = config.get(key)
        if value is None or isinstance(value, (int, float, bool)) or isinstance(value, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            result[key] = value
        else:
            result[key] = "not_available"
    category_keys = {"core_stock_apis", "technical_indicators", "fundamental_data",
                     "news_data", "macro_data", "prediction_markets"}
    for key, allowed in (("data_vendors", category_keys), ("tool_vendors", IDEMPOTENT_READS)):
        result[key] = {k: public_label(v) for k, v in (config.get(key) or {}).items() if k in allowed}
    return result


def render_markdown(facts):
    # The same final object is the only source, including incomplete state.
    return "# 运行审计\n\n```json\n" + json.dumps(facts, ensure_ascii=False, indent=2, allow_nan=False) + "\n```\n"


class AuditSession:
    @classmethod
    def begin(cls, *, run_dir, descriptor, config, stats_handler):
        self = cls()
        self.run_dir = Path(run_dir)
        self.config = config
        self.stats_handler = stats_handler
        self.run_id = descriptor.get("run_id") or uuid4().hex
        self.ticker = descriptor.get("ticker")
        self.trade_date = descriptor.get("trade_date")
        self.analysts = [v for v in descriptor.get("analysts", [])
                         if v in {"market", "social", "news", "fundamentals"}]
        self.started = datetime.now(UTC).isoformat()
        self.clock = time.perf_counter()
        self.budget = RecoveryBudget(config.get("app_retry_max_attempts", 0))
        self._lock = threading.Lock()
        self._errors, self._fallbacks, self._sources = {}, {}, {}
        self._portfolio_approval_counts = {}
        self._portfolio_approval_last_status = None
        self._finished = False
        self.audit_incomplete = False
        self.final = None
        self._scope = ExitStack()
        self._scope.enter_context(reliability_scope(self.budget, self._observe))
        self._scope.enter_context(fallback_recording_scope(self._fallback))
        try:
            self._validate_path()
            self._write("run_audit.json", self._json(self._facts("running")))
        except Exception:
            self.audit_incomplete = True
        return self

    def _validate_path(self):
        safe_ticker_component(self.ticker)
        if date.fromisoformat(self.trade_date).isoformat() != self.trade_date:
            raise ValueError("Invalid audit date")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", self.run_id):
            raise ValueError("Invalid audit run identifier")
        base = Path(self.config.get("results_dir", self.run_dir.parent)).resolve()
        if not self.run_dir.resolve().is_relative_to(base):
            raise ValueError("Audit directory outside results root")
        if not (self.run_dir / "audit").resolve().is_relative_to(self.run_dir.resolve()):
            raise ValueError("Audit path escapes run directory")

    def _observe(self, event):
        with self._lock:
            if event.get("kind") == "failure":
                category = ErrorCategory(event["category"])
                key = (category.value, public_label(event["component"]), public_label(event["operation"]))
                type_name = safe_exception_type(event.get("exception_type")) if category is ErrorCategory.UNKNOWN else None
                count, previous_type = self._errors.get(key, (0, type_name))
                # Preserve the existing bucket and omit a type if the observations disagree.
                self._errors[key] = (count + 1, type_name if type_name == previous_type else None)
            elif event.get("kind") == "source":
                operation, vendor = public_label(event["operation"]), public_label(event["vendor"])
                status = event["status"] if event["status"] in {"success", "failed", "exhausted"} else "unknown"
                key = (operation, vendor, status)
                self._sources[key] = self._sources.get(key, 0) + 1
            elif event.get("kind") == "portfolio_approval" and not self._finished:
                status = event.get("status")
                if isinstance(status, str) and status in _PORTFOLIO_APPROVAL_STATUSES:
                    self._portfolio_approval_counts[status] = self._portfolio_approval_counts.get(status, 0) + 1
                    self._portfolio_approval_last_status = status

    def _fallback(self, event):
        with self._lock:
            reason = ErrorCategory(event["reason_category"]).value
            key = tuple(public_label(event[k]) for k in ("component", "operation", "from_target", "to_target"))
            key += (reason, event["guarantee_degraded"] is True)
            self._fallbacks[key] = self._fallbacks.get(key, 0) + 1

    def _facts(self, status, final_state=None):
        with self._lock:
            errors = []
            for (category, component, operation), (count, type_name) in sorted(self._errors.items()):
                error = {"category": category, "component": component, "operation": operation, "count": count}
                if type_name is not None:
                    error["exception_type"] = type_name
                errors.append(error)
            fallbacks = [{"component": k[0], "operation": k[1], "from_target": k[2], "to_target": k[3],
                              "reason_category": k[4], "guarantee_degraded": k[5], "count": v}
                         for k, v in sorted(self._fallbacks.items())]
            sources = [{"operation": k[0], "vendor": k[1], "status": k[2], "count": v}
                       for k, v in sorted(self._sources.items())]
            portfolio_approval = None
            if self._portfolio_approval_counts:
                portfolio_approval = {
                    "attempts": sum(self._portfolio_approval_counts.values()),
                    "counts": {status: self._portfolio_approval_counts.get(status, 0)
                               for status in _PORTFOLIO_APPROVAL_STATUSES},
                    "last_status": self._portfolio_approval_last_status,
                }
        usage = (dict(self.stats_handler.audit_snapshot()) if hasattr(self.stats_handler, "audit_snapshot")
                 else {"llm_calls": None, "total_tokens": None, "usage_status": "unknown",
                       "sdk_attempts": "not_available"})
        artifacts = []
        relative = self._artifact_path(self.config.get("memory_log_path"), allow_default_decision_log=True)
        if relative is not None:
            artifacts.append(relative)
        state = final_state if isinstance(final_state, dict) else {}
        rating = run_rating(state) if state.get("final_trade_decision") else None
        decision = state.get("final_trade_decision")
        reference = None
        if (isinstance(decision, str) and decision.strip()
                and (entry := self._find_entry(decision)) is not None):
            # Link the entry this run actually owns; a blocked duplicate gets none.
            reference = {"path": entry[0], "entry_digest": decision_digest(decision),
                         "digest_recipe": _DIGEST_RECIPE}
        facts = {
            "schema_version": "1.0",
            "run": {"run_id": self.run_id, "ticker": public_label(self.ticker),
                    "trade_date": public_label(self.trade_date), "started_at": self.started,
                    "ended_at": datetime.now(UTC).isoformat() if status != "running" else None,
                    "duration_seconds": time.perf_counter() - self.clock,
                    "status": status, "audit_status": "incomplete" if self.audit_incomplete or status == "running" else "complete"},
            "config": {**_config_summary(self.config), "analysts": self.analysts},
            "usage": usage,
            "reliability": {"errors": errors, "application_retry": self.budget.snapshot(),
                            "technical_fallback_count": sum(x["count"] for x in fallbacks),
                            "fallbacks": fallbacks, "sources": sources},
            "result": {"final_rating": rating if rating in (*RATINGS_5_TIER, RATING_REVIEW) else None,
                       "has_final_decision": bool(state.get("final_trade_decision"))},
            "artifacts": {"base": "results_dir", "paths": sorted(set(artifacts))},
        }
        if portfolio_approval is not None:
            facts["portfolio_approval"] = portfolio_approval
        if reference is not None:
            facts["decision_log_ref"] = reference
        return facts

    def _find_entry(self, decision):
        """The (relative path, stored body) of the log entry this run wrote.

        ``None`` when the run has no trusted Decision Log or the log does not
        hold this run's decision verbatim: a re-run of the same ticker and date
        is dropped by the log's dedup guard, and that entry belongs to the run
        that wrote it. A matching body is the only linkage proven; it does not
        by itself show which run stored it.
        """
        relative = self._artifact_path(self.config.get("memory_log_path"),
                                       allow_default_decision_log=True)
        if relative is None:
            return None
        path = Path(self.config.get("results_dir", self.run_dir.parent)).resolve() / relative
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            return None
        body = decision_body(decision)
        for _key, _rating, stored in _entry_bodies(text):
            if stored == body:
                return relative, stored
        return None

    def _artifact_path(self, candidate, *, allow_default_decision_log=False):
        if candidate is None:
            return None
        base = Path(self.config.get("results_dir", self.run_dir.parent)).resolve()
        path = Path(candidate).resolve()
        if path.is_relative_to(base):
            relative = path.relative_to(base).as_posix()
        elif allow_default_decision_log:
            # Allow only the built-in logs/ and memory/ pair under the trusted home.
            home = Path(default_config._TRADINGAGENTS_HOME).resolve()
            if base != home / "logs" or path != home / "memory" / "trading_memory.md":
                return None
            relative = "../memory/trading_memory.md"
        else:
            return None
        if path.is_file() and public_label(relative) != "not_available":
            return relative
        return None

    def record_saved_reports(self, paths):
        """Link explicit successful save results after finish; never scan old reports."""
        if not self._finished or self.final is None:
            return
        try:
            safe_paths = {relative for path in paths
                          if (relative := self._artifact_path(path)) is not None}
            if not safe_paths:
                return
            self.final["artifacts"]["paths"] = sorted(set(self.final["artifacts"]["paths"]) | safe_paths)
            self._write("run_audit.md", render_markdown(self.final))
            self._write("run_audit.json", self._json(self.final))
        except Exception:
            self.audit_incomplete = True
            self.final["run"]["audit_status"] = "incomplete"
            try:
                self._write("run_audit.md", render_markdown(self.final))
                self._write("run_audit.json", self._json(self.final))
            except Exception:
                pass

    @staticmethod
    def _json(facts):
        return json.dumps(facts, ensure_ascii=False, indent=2, allow_nan=False) + "\n"

    def _write(self, name, content):
        self._validate_path()
        folder = self.run_dir / "audit"
        folder.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder,
                                             prefix=".audit-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(content)
            os.replace(temp, folder / name)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def finish(self, *, status, final_state=None, error=None):
        if self._finished:
            return self.final
        self._finished = True
        try:
            if error is not None:
                failure = classify_error(error, component="cli", operation="run_analysis")
                self._observe({"kind": "failure", "category": failure.category.value,
                               "component": "cli", "operation": "run_analysis",
                               "exception_type": failure.exception_type})
            self.final = self._facts(status, final_state)
            self._write("run_audit.md", render_markdown(self.final))
            self._write("run_audit.json", self._json(self.final))
        except Exception:
            self.audit_incomplete = True
            if self.final is not None:
                self.final["run"]["audit_status"] = "incomplete"
                # Best effort only: inability to write never changes the outcome.
                try:
                    self._write("run_audit.md", render_markdown(self.final))
                    self._write("run_audit.json", self._json(self.final))
                except Exception:
                    pass
        finally:
            self._scope.close()
        return self.final
