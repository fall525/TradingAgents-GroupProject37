"""Validate the owned Stage 3 registry, references and structural contracts offline."""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path


def validate(value, schema, label="registry"):
    """Validate the limited JSON Schema vocabulary used by the owned registry."""
    supported = {"$schema", "type", "const", "enum", "properties", "required",
                 "additionalProperties", "items", "minItems", "minLength", "pattern", "minimum"}
    if set(schema) - supported:
        raise ValueError(f"{label}: unsupported schema vocabulary")
    kinds = {"object": dict, "array": list, "string": str, "integer": int}
    kind = schema.get("type")
    if kind and (kind not in kinds or type(value) is not kinds[kind]):
        raise ValueError(f"{label}: expected {kind}")
    if "const" in schema and value != schema["const"]:
        raise ValueError(f"{label}: constant mismatch")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{label}: invalid enum")
    if kind == "object":
        if set(schema.get("required", [])) - set(value):
            raise ValueError(f"{label}: required field missing")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError(f"{label}: unexpected field")
        for key, item in value.items():
            if key in properties:
                validate(item, properties[key], f"{label}.{key}")
    elif kind == "array":
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{label}: array too short")
        for index, item in enumerate(value):
            validate(item, schema.get("items", {}), f"{label}[{index}]")
    elif kind == "string":
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"{label}: text too short")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError(f"{label}: invalid pattern")
    elif kind == "integer" and value < schema.get("minimum", value):
        raise ValueError(f"{label}: value too small")


def contained_file(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Registry reference is outside the project or unavailable")
    return path


def check(root, registry=None):
    root = Path(root).resolve()
    folder = root / "docs/stage03/governance"
    schema = json.loads((folder / "req-schema.json").read_text(encoding="utf-8"))
    registry = registry or json.loads((folder / "requirements.yaml").read_text(encoding="utf-8"))
    validate(registry, schema)
    seen = set()
    for requirement in registry["requirements"]:
        if requirement["id"] in seen:
            raise ValueError("Duplicate requirement ID")
        seen.add(requirement["id"])
        enforcement = requirement["enforcement"]
        if (not enforcement.startswith("src/tradingagents/agents/stage3_")
                and enforcement != "tools/apply_stage03.py"):
            raise ValueError("Enforcement reference is outside the owned Stage 3 modules")
        ast.parse(contained_file(root, enforcement).read_text(encoding="utf-8"))
        for test in requirement["tests"]:
            if not test.startswith("test/offline/test_stage3_"):
                raise ValueError("Test reference is outside the Stage 3 offline suite")
            tree = ast.parse(contained_file(root, test).read_text(encoding="utf-8"))
            if not any(isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
                       for n in ast.walk(tree)):
                raise ValueError("Referenced test file has no tests")
    boundaries = {
        "stage3_guard.py": ("tradingagents.agents",),
        "stage3_quality.py": ("tradingagents.agents",),
        "stage3_voting.py": ("tradingagents.agents",),
        "stage3_portfolio.py": ("tradingagents.agents",),
        "stage3_text.py": ("tradingagents.agents", "tradingagents.message_content"),
        "stage3_approval.py": (
            "tradingagents.agents.rating", "tradingagents.agents.stage3_guard",
            "tradingagents.agents.stage3_portfolio", "tradingagents.dataflows.date_window",
            "tradingagents.dataflows.symbols", "tradingagents.portfolio_review.approval",
            "tradingagents.reliability",
        ),
    }
    for name, allowed in boundaries.items():
        tree = ast.parse((root / "src/tradingagents/agents" / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = ([node.module] if isinstance(node, ast.ImportFrom) and node.module
                       else [alias.name for alias in node.names] if isinstance(node, ast.Import)
                       else [])
            for module in modules:
                if module.startswith("tradingagents.") and not any(
                    module == prefix or module.startswith(prefix + ".") for prefix in allowed
                ):
                    raise ValueError("Stage 3 module crosses its agent import boundary")
                if module.split(".")[0] in {
                    "requests", "httpx", "httpx2", "yfinance", "socket", "aiohttp",
                    "urllib", "openai", "anthropic", "google",
                }:
                    raise ValueError("Direct network dependency in a Stage 3 module")
    factories = {"trader/trader.py": "create_trader",
                 "risk_mgmt/aggressive_debator.py": "create_aggressive_debator",
                 "risk_mgmt/conservative_debator.py": "create_conservative_debator",
                 "risk_mgmt/neutral_debator.py": "create_neutral_debator"}
    for relative, name in factories.items():
        tree = ast.parse((root / "src/tradingagents/agents" / relative).read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        if ([a.arg for a in function.args.args] != ["llm"] or function.args.vararg
                or function.args.kwarg or function.args.kwonlyargs or function.args.posonlyargs):
            raise ValueError("Existing agent factory signature changed")
    return {"status": "passed", "scope": "Stage3", "requirements": len(seen),
            "checks": ["owned_schema", "references", "syntax", "import_boundary", "factory_signatures"],
            "runtime_tests": "run the offline suite separately"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print(json.dumps(check(args.root), indent=2))


if __name__ == "__main__":
    main()
