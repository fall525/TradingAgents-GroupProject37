# Python 314 Startup Support

## Context

A first run needs an installed interpreter, compatible dependencies, a selected provider and private credentials. An offline test pass does not establish that a remote account is configured. The former script constructed a graph at import time and used the default provider before the operator had checked those settings.

## Decision

Keep the five-stage graph, state, discussion and approval interfaces. Support the requested Python 3.14 environment with explicit conditional dependency floors and a reproducible dependency file. Keep Python 3.13 compatibility as a separate regression target.

Use the existing CLI for the script entry point. Importing the script must not start an analysis. Add an offline doctor command which reports the effective tier configuration and missing variable names without printing credential values or contacting a provider.

Provide a DeepSeek environment template. Real credentials remain local. Configuration checks do not claim that a key, balance, model entitlement or network connection has been verified. No failure is replaced with a simulated trading decision.

## Verification

Run dependency consistency, warning-sensitive imports, startup negative controls, the complete offline suite and committed Git gates. Keep optional authenticated service checks separate from deterministic regression. Record the interpreter and actual results in the delivery manifest.
