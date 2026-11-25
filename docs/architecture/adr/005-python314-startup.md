# Python 314 Startup Support

## Context

A first run needs an installed interpreter, compatible dependencies, a selected provider and private credentials. An offline test pass does not establish that a remote account is configured. The former script constructed a graph at import time and used the default provider before the operator had checked those settings.

## Decision

Keep the five-stage graph, state, discussion and approval interfaces. Support the requested Python 3.14 environment with explicit conditional dependency floors and a reproducible dependency file. Keep Python 3.13 compatibility as a separate regression target.

Use the existing CLI for the script entry point. Importing the script must not start an analysis. Add an offline doctor command which reports the effective tier configuration and missing variable names without printing credential values or contacting a provider.

Provide a DeepSeek environment template. Real credentials remain local. Configuration checks do not claim that a key, balance, model entitlement or network connection has been verified. No failure is replaced with a simulated trading decision.

## Rationale

| Alternative | Reason |
| --- | --- |
| Raise every dependency floor unconditionally for 3.14 | Rejected because it would also move the Python 3.13 regression baseline; environment markers keep the higher floors scoped to 3.14 |
| Keep the former script that built the graph and used a default provider at import time | Rejected because an import would perform work before the operator had reviewed the tier settings |
| Treat an offline test pass as evidence that the remote account is usable | Rejected because an offline pass does not show a key, balance, model entitlement or network connection exists |
| Generate a `.env` that already contains a credential | Rejected because a generated or committed key misrepresents local configuration; a blank template keeps the secret local |

## Verification

Run dependency consistency, warning-sensitive imports, startup negative controls, the complete offline suite and committed Git gates. Keep optional authenticated service checks separate from deterministic regression. Record the interpreter and actual results in the delivery manifest.

## Consequences and limits

The project keeps `requires-python >= 3.11` and adds 3.14-only floors for `langchain-core` and `pydantic`; `requirements-py314.lock` records the resolved set. A dependency change requires a regenerated lock and a fresh consistency check.

Two interpreter targets remain. CI runs 3.13 and local development runs 3.14, so a result from one is not evidence for the other. The CLI stays the only entry point and importing the script does not start an analysis.

`doctor` reports the effective tier provider, model and endpoint together with the names of missing variables, and redacts credential values. A passing report does not establish account validity, balance, entitlement or network access, and a failure produces a report rather than a simulated trading decision. Real keys remain in a local `.env`; `.env.deepseek.example` ships blank.

## Reopen conditions

Reopen this decision when any of the following changes. Record the changed assumption and the failing check or measurement that exposed it.

| Trigger | What to review |
| --- | --- |
| Interpreter support changes: CI moves off 3.13, or 3.14 is dropped as a target | Revisit the conditional floors, environment markers and the lock file together, then rerun dependency consistency on every supported interpreter |
| A pinned dependency publishes a release that breaks 3.14, or a floor must move | Regenerate `requirements-py314.lock` and rerun the warning-sensitive imports and the full offline suite |
| The startup entry contract changes: the script begins work at import time, or a provider becomes the default before selection | Recheck that importing does not start an analysis and that `doctor` still reports before any provider request is sent |
| Provider configuration changes: a new provider, credential variable or endpoint rule | Extend `inspect_startup` and the template together, keeping secret redaction and the no-request guarantee |
| A request to verify a live key, balance, entitlement or network access | This is a new decision; `doctor` deliberately checks local configuration only and cannot claim those results |
