# Stage 2 to Stage 3 Interface

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## 1 Responsibility boundary

Stage 2 produces the research plan. Stage 3 reads that plan, forms a Trader proposal and completes risk discussion and optional voting. The graph initializer and Stage 1 producers supply the surrounding run identity, reports and risk initialization. Those surrounding fields are not all outputs newly created by Research Manager.

The existing Research Manager factory is `create_research_manager(llm)`. Its node returns exactly `investment_plan` and a complete `investment_debate_state`. Stage 3 adds no mandatory `research_verification` or `research_state` dependency.

## 2 Required and carried input fields

| Field | Provider | Contract |
| --- | --- | --- |
| `investment_plan` | Research Manager | Nonempty string in the existing rendered plan format |
| `investment_debate_state` | Research Manager | Carried upstream dictionary, not required or validated by the Stage 3 guard |
| `company_of_interest` | Run initializer | Nonempty instrument string |
| `trade_date` | Run initializer | Nonempty analysis-boundary string |
| `market_report` | Market producer or initializer | String, possibly empty |
| `sentiment_report` | Sentiment producer or initializer | String, possibly empty |
| `news_report` | News producer or initializer | String, possibly empty |
| `fundamentals_report` | Fundamentals producer or initializer | String, possibly empty |
| `risk_debate_state` | Run initializer | Complete risk dictionary with empty text fields and zero count for fresh entry |
| `asset_type` | Run initializer | Optional `stock` or `crypto`, default `stock` |
| `instrument_context` | Run initializer | Optional identity text, default empty string |
| `portfolio_context` | Caller and initializer | Optional account background text, default empty string |
| `analyst_quality` | Stage 1 | Optional producer-owned quality dictionary |

All required report keys must exist, even when that report was not selected. Empty text means unavailable content, rather than a missing schema field. The frozen research field is `investment_plan`. The guard does not validate or fingerprint `investment_debate_state`. Missing account background means unknown account state and does not imply sufficient cash or no holdings.

## 3 Research behavior

The plan uses Recommendation, Rationale and Strategic Actions, with the existing five-tier research rating. The Trader continues to select Buy, Hold or Sell independently. Stage 3 checks that the received plan is nonblank, rather than duplicating the research parser.

The supplied `research_enabled` path validates structured or text output and has a bounded repair policy. Content that remains invalid at budget exhaustion produces an explanatory procedural Hold. Timeout and other runtime failures propagate and do not become Hold. The ordinary comparison path remains available.

A procedural research Hold remains legitimate upstream text. It does not force the Trader action to Hold. Research-owned internal details are not extra Stage 3 acceptance fields.

## 4 Report quality

Canonical quality keys are `market`, `sentiment`, `news` and `fundamentals`. The graph selector `social` maps to sentiment. Stage 1 uniquely owns the `analyst_quality` declaration, merge reducer and analyst export key.

Envelope status is ok, partial, missing or unknown. Error belongs to `findings[].severity`, not to a status value. Identity, schema and report-copy consistency are checked when consuming quality. A report-level error excludes its direct report. A warning restricts use. Supplied malformed metadata is not treated as genuine absence.

Stage 3 preserves original reports and quality. Empty or whitespace-only content is missing even when an envelope says ok. A CHECK-ERROR marker excludes direct evidence and otherwise produces unknown quality. Missing content, error findings and a declared missing status retain their missing disposition. Its filtered views exclude unavailable reports and apply one local quality summary. It does not also append the upstream renderer, avoiding duplicate summaries. Under compatible policy, genuinely absent quality permits directional ballots only with different available report fields and still requires portfolio review. Strict policy requires normal quality support.

## 5 Failure and state handling

Missing or invalid required inputs fail before successful Trader commitment. Runtime exceptions retain their failure path. Stage 3 does not invent failed analyst reports or accept altered research, proposal, risk or quality as the same frozen run.

Fresh Stage 3 entry starts with clean risk, control and vote state. Pending work resumes only with compatible persisted state and saved configuration. Control remains `stage3.control.v6`, vote remains `stage3.vote.v4` and graph layout remains `stage3=portable-state-v6`.

The initial risk dictionary contains `history`, the three per-role histories, `latest_speaker`, the three current-response fields and `count`. Nested dictionaries are complete replacements in ordinary state updates, rather than automatic deep merges.

## 6 Joint acceptance

Joint checks must call the actual Research Manager and Stage 3 boundary with fixed data or controlled models. Cover valid structured and text plans, content repair, procedural Hold, runtime failure, missing report content, report-level errors, malformed quality and preserved original text.

The handover includes source locations, callable examples, outputs and test results. Fault-injection cases cover isolated boundaries, and joint checks exercise the actual modules. Numerical account approval follows this interface.
