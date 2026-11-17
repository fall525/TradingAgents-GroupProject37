# End to End System Review

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## 1 System behavior

The pipeline carries analyst reports through research, Trader and risk discussion, Portfolio Manager judgment and optional simulated approval. Each boundary preserves its source fields and rejects incompatible input before it becomes a successful downstream decision.

The existing research interface and Stage 3 control and vote formats remain in place. The implementation validates each boundary and returns an advisory result with optional simulated account approval.

## 2 Analyst and research boundaries

| Boundary | Required behavior | Verification method |
| --- | --- | --- |
| Report text and quality | Empty content is unavailable even if an envelope says ok | Compare Stage 2 exclusion with the Stage 3 effective view |
| Checker failure | A CHECK-ERROR finding excludes direct evidence, with missing-content and error rules taking precedence | Force the checker failure and preserve the original envelope |
| Prefetch lifecycle | A failed, empty or disabled analyst turn does not leak staged source outcomes to a later run | Run repeated analyst calls and failure paths on the same worker |
| Upstream quality summary | Flag-heavy input stays within the conservative ceiling of 300 UTF-8 bytes | Exercise long labels and findings, then check encoded length |
| Research plan | Existing rendered plan and bounded repair behavior remain unchanged | Call the actual Research Manager with controlled replies and terminal errors |

Original report and envelope values remain in state. Stage 3 uses filtered views. An absent summary is not proof of healthy data. A procedural research Hold is valid upstream text and does not force the Trader to copy that action.

The shared `tradingagents.message_content` reader now normalizes supported visible fragments across analyst turns, research, text fallback, portfolio judgment and Stage 3. Plain strings stay unchanged. Text and output_text fragments contribute visible text, while reasoning, thinking and tool blocks do not become report or debate prose. Message copies retain tool calls, identifiers, usage and additional protocol metadata. Empty or malformed visible content still follows each layer's existing validation path.

`test_message_content_boundaries.py` covers these paths, including the Research Manager's opt-in validation and the shared structured-to-text helper. This changes message handling without adding research state fields or changing the Portfolio Manager's rating parser.

## 3 Trader risk and voting boundaries

Every explicit action line must contain Buy, Hold or Sell and agree with the other action lines. A supported earlier action cannot hide a later invalid one. Bold labels work with either colon placement. Reasoning text is not searched for action words.

The visible-text reader accepts plain strings and supported text fragments. It excludes reasoning and tool metadata and rejects content with no visible text. Empty lists and blank text blocks cannot become a risk speech through dictionary stringification.

Ballot fallback accepts one JSON object or a complete JSON fence. It handles supported newline and fence capitalization while rejecting duplicate object keys, extra properties, blank reasons and invalid evidence references. The existing order, complete histories, integer weights and unique tally checks remain active.

Verification uses `test_stage3_content_blocks.py`, `test_stage3_cross_layer_quality.py` and the existing contract, quality, voting and graph suites. Fault cases sit beside valid controls so rejection is not obtained by disabling the normal route.

## 4 Portfolio receiving and saved replay

The manager entry validates the committed READY receipt and saved voting mode. With voting enabled, the ticket must be FINALIZED and consistent. With voting disabled, a non-None ticket is rejected.

Before judgment, the receiver copies the valid receipt and risk snapshot. After judgment, it checks that protected evidence and history still match. It stores `stage3.portfolio_record.v1` under `risk_debate_state["stage3_handoff"]`. This changes no top-level state channel or graph node and adds nothing to model context.

The original reader remains for pre-manager state. `read_stage3_result_handoff()` validates completed state and JSON-reloaded logs through the retained record. Missing records, changed history and changed protected evidence are rejected. Graph and CLI checks exercise both voting modes and saved result reload.

## 5 Simulated approval and business review

The bridge requires a completed manager result. It checks the rating against the decision text and maps Buy or Overweight to BUY, Hold to HOLD, and Underweight or Sell to SELL. It calls the existing Stage 4 engine with explicit snapshot, rule, limits and review status.

| Input or restriction | Required outcome |
| --- | --- |
| Missing structured input | blocked before quantity approval |
| Nonfinite amount, invalid type or Boolean integer | blocked |
| Wrong symbol or unsupported stock identity | blocked |
| Crypto input to the integer-share engine | blocked |
| Invalid or future boundary | blocked |
| Intraday quote without a timezone | blocked |
| Quote date different from the analysis boundary after UTC conversion | blocked |
| Risk restriction or changed manager direction without accepted review | review_required |
| Rejected review | blocked |
| Cleared review bound to different evidence or inputs | review_required |

The business binding covers the receipt, manager decision and rating, memory inputs, complete snapshot, sizing rule and limits. A reviewer identity and reason are required with a supplied disposition. A clean unchanged candidate may use NOT_REQUIRED. Restrictions require a matching accepted disposition. The bridge supplies review status explicitly.

The Stage 4 engine validates dataclasses built directly as well as values created through factory methods. Transaction-amount limits constrain selling and buying. The reference quantity uses the current Portfolio Manager direction. A valid zero-share outcome is approved as an effective HOLD, with unchanged account values. Finite and nonnegative account results are checked before returning approval.

Tests in `test_stage3_approval_bridge.py` and `test_portfolio_approval_boundaries.py` cover the mapping, bindings, missing inputs and malformed values. Controlled graph and CLI runs verify pending review, accepted review, stale review and wrong-symbol rejection with actual modules.

## 6 Runtime memory and audit boundaries

The Portfolio Manager's local text fallback records one eligible switch before the request. A later text failure still propagates. Real SDK timeout, authentication, network and rate-limit exceptions retain their runtime classification instead of being mistaken for parse failures.

HTTP error redaction retains only a validated numeric status. It removes the request, response and exception chain that could expose credentials. Authentication remains terminal, while rate limits and temporary provider faults retain their configured recovery path. Independent cases exercise the actual router and audit classification after redaction.

CLI logging handlers and model callbacks are restored when a run finishes or fails. Later runs do not modify an earlier run's log or report files. Memory parsing respects record boundaries and explicit settlement state. Generated text cannot create an extra settled lesson or make the next genuine decision disappear.

Outcome memory accepts settlement only when raw and benchmark-relative returns are finite real numbers, exclude Booleans and remain representable as finite percentages. Invalid values leave the decision unresolved. Price preparation excludes missing, nonpositive and nonfinite closes. Return values are checked before reflection generation and before storage. Malformed legacy outcomes remain visible in the log for traceability but are excluded from resolved agent context.

Inside an active audit scope, returned approval outcomes add an optional portfolio_approval block with attempts, status counts and last status. It is absent when there are no such events. It does not change advisory outcome or copy unsafe event payloads. Business review remains distinct from technical fallback.

Verification includes `test_quality_audit_lifecycle.py`, `test_cli_run_isolation.py`, `test_m1_reliability.py`, memory suites and `test_portfolio_approval_audit.py`. The test definitions cover real SDK exception objects and sequential-run isolation as well as ordinary success paths.

## 7 Validation artifacts and integration responsibilities

The container context excludes environment variants that may contain credentials and retains the two checked-in example templates. The Dockerfile and Compose configuration define the container entry points.

Validation uses the supplied master snapshot and the integrated source. `docs/stage03/governance/delivery-manifest.json` records the executed checks for the declared hashes. Graph and CLI checks use fixed inputs and controlled model replies.

graph.approve_result() returns a simulated account after-state. graph.approve_portfolio() uses the same strict Stage 3 checks and can apply an approved result to a supplied local AccountStore. That ledger has duplicate and version checks. It does not send broker orders. The caller controls reviewer authority and retains the full numerical inputs. Digests detect stale or inconsistent data rather than authenticating a hostile caller.

The snapshot provider must supply cash, price and monetary limits in one declared currency. There is no automatic exchange-rate conversion or machine-readable quote-currency field in the current graph. This remains an explicit adapter responsibility.

The shared D7 checker retains the original repository rules. Existing shared use-log entries, comments and formatting remain unchanged. Stage 3 records are appended to the same list. The manifest records the checker command and result separately from runtime checks.

The owner reviews the genuine session evidence and shared-file scope through the functional PR into master. The PR is created ready for review with automatic merge disabled. The actual Python checks and blocking gates job and required source-owner reviews precede merge. The original CI workflow and governance checkers remain unchanged. The course checklist assigns supporting team evidence and acceptance work.
