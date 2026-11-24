# Stage 3 report revisions for CUN Zhuohong

Sections 3.3 and 5.2 contain the report text. The other passages follow in the order they appear in the team report.

### 3.3 Stage 3 — Trader, Risk Discussion, and Controlled Handoff

In the existing graph, the Trader read the Research Manager’s `investment_plan`. The Portfolio Manager received the proposal after three risk analysts had a chance to discuss it. What counted as complete was unclear. A Trader reply could give two conflicting actions, and a debate could last several turns even if one analyst never spoke. We kept the agents and research interface specified in the Stage 3 integration ADR. We checked each contribution before updating shared state. Stage 4 retained ownership of account inputs and responsibility for calculating share quantities.

The Trader proposes Buy, Hold, or Sell. The guard looks for explicit action declarations in the visible reply, including any in Markdown lists, and checks that they all agree. This still leaves room for a Trader recommending Buy to discuss reasons to sell. In each risk round, the Aggressive analyst speaks first. The Conservative analyst follows, then the Neutral analyst. The guard checks the speaker and the turn count. Each speaker must append the same new argument to their own history and to the shared debate, leaving earlier speeches intact. The checkpoint tests interrupt a debate, resume it, and check that the speeches already made are still there.

Stage 3 reads the four analyst reports with any quality envelopes from Stage 1. If a report has an error-level finding, its original text stays in shared state. Stage 3 leaves it out of the evidence it sends to the Trader and risk analysts.

Voting is off by default. When voting is enabled, each risk analyst casts one ballot after the last round. If quality metadata is present, a Buy or Sell ballot must cite an `ok` report. Some older runs lack quality metadata. Under the compatible policy, a directional ballot in those runs must cite two distinct available report fields. The handoff receipt flags the evidence for portfolio review. The votes have equal weight by default. The code counts them without another model call, and a tie stops the handoff. If the vote changes the Trader’s direction, the revised proposal drops the original entry, stop, and sizing guidance. The receipt flags it for review.

With or without a vote, the receiver validates a `stage3.portfolio_handoff.v1` receipt before calling the Portfolio Manager. The receipt records the original and current directions, the quality of the evidence, and reasons for review. The manager reads the proposal and debate history from the existing text fields. Its judgment changes the debate state. To keep a record of what the manager received, the receiver saves the original receipt and risk snapshot under `risk_debate_state["stage3_handoff"]`. The approval code can check them using the saved run settings. The receipt carries `execution_authorized=false`. After the manager gives its judgment, a separate Stage 4 call calculates the simulated quantity. It uses the account snapshot, quote, sizing rule, portfolio limits, and any required business review.

### 5.2 Individual Reflections

#### CUN Zhuohong — 60580313

I was responsible for the Trader’s proposal, the risk discussion and optional vote, and the handoff to the Portfolio Manager. While reviewing the coding agent’s work, I saw the Trader write Sell in a Markdown bullet and Buy on the last line. The guard accepted Buy and the proposal reached `READY`. I hesitated over the bullet because our prompt asked the Trader to use lists. Rejecting lists would break valid replies too. I wanted tests for both. If the actions conflicted, the guard had to reject the proposal. If both lines said Buy, it had to keep the original text. I now look closely at where the Trader declares its action. A Buy proposal can still give a reason to sell.

In a separate test, `SUI-USDC` was labelled as a stock. The simulated ledger showed a purchase of 27 shares. I kept the fix in the Stage 3 approval bridge. Checking the Trader’s action alone would have missed that purchase. The regression test began with an entry in the ledger. After the bridge rejected the pair, we checked that the file was unchanged. We checked that valid stock symbols such as `BRK-B` and `0700.HK` still passed. I approved 24 regression cases before either fix was implemented. Next time I would work through these examples with the Stage 4 owner as we define the handoff. I would want us to agree on what the saved state should contain after a rejection.

## Revisions elsewhere in the report

### §2.2 · Replace the paragraph beginning “The Stage 3–4 interface”

The Trader proposes Buy, Sell, or Hold before the risk discussion begins. All three risk analysts speak in each configured round. If voting is enabled, their final vote can change the direction passed to the Portfolio Manager. The `stage3.portfolio_handoff.v1` receipt identifies the instrument and trade date. It records both the original and reviewed directions and carries `execution_authorized=false`. The Portfolio Manager gives the final advisory judgment. Stage 4 then calculates how many shares it can approve in the simulation. It uses the supplied account data and price, the portfolio limits, and the outcome of any required review.

### §3.4 · Replace the last sentence of the second paragraph, beginning “A compatibility reader can construct…”

The integrated graph checks the receipt stored with the Portfolio Manager’s completed result. It uses the saved Stage 3 settings. Standalone Stage 4 callers can use a separate reader for older state fields.

### §4.1 · Insert after the opening paragraph as an example of cross-stage acceptance testing

We replayed the same fixed inputs through the graph API and the streaming CLI. With voting enabled, the Trader proposed Buy. All three risk analysts voted Hold, and the Portfolio Manager gave a final rating of Buy. When we reloaded the JSON, the Stage 3 receipt matched the one already in memory. The first approval request returned `REVIEW_REQUIRED` with no quantity. Once the review cleared that decision for that account snapshot, the simulation approved ten shares at USD 10 each, reaching the USD 100 transaction cap. Changing just the account version sent the request back for review.

### §4.3 · Table 2, Ambiguity resolution

Replace “upstream `READY` status from `execution_authorized=false`” with “a completed Stage 3 handoff (`READY`) from Stage 4 approval of a share quantity”. `READY` means the discussion and any enabled vote have finished. The same receipt still carries `execution_authorized=false`.

### §4.3 · Table 3, S3 row

| Stage | Failure Mode | Agent Output & Why Initial Checks Passed | Human Intervention & Permanent Guard Added |
|---|---|---|---|
| S3 | Conflicting Trader actions, ambiguous ballots, and unsupported instruments entering stock approval | A Trader proposal reached `READY` with Sell in a list and Buy on the last line. A test ledger recorded a 27-share purchase of `SUI-USDC` after the pair was labelled as a stock. Earlier checks let reasoning or tool metadata into the reply text. They also accepted ballots with duplicate keys. | Only visible text enters the proposal. The guard checks each explicit action line, and the ballot reader rejects duplicate keys. A graph test checks that blocking the pair preserves an existing simulated ledger. Other tests check that share-class and regional stock symbols still pass. |

### §4.3 and §4.4 · Sources for the review findings

Replace the sentence beginning “Each intervention” after Table 3.

The team recorded how it reproduced defects and checked fixes in its development transcripts, project and stage review memos, bug diary, and regression tests.

Add the Stage 3 evidence after the opening paragraph of §4.4.

On 18 November, CUN Zhuohong approved 24 regression cases for two Stage 3 fixes. With the old code, 18 cases reproduced the defects and six compatibility checks passed. After the fixes, the full offline suite recorded 2,707 passes on the working branch. An isolated run combining the branch with team revision `ac4d691` gave 2,765 passes. Both runs skipped four tests on Windows. The Stage 3 review memo and `docs/ai-use-log.yaml` record the approval and results.

### §5.1 · Table 4, team member row

| Member | Primary Responsibilities | Additional Contributions | Relative Contribution |
|---|---|---|---:|
| CUN Zhuohong (60580313) | Stage 3 Trader proposals, risk discussion, and optional voting | Integrated the Stage 3 handoff with Stage 4 approval, reviewed code across stages, and tested for regressions | 1.0 |

Use `CUN Zhuohong` in the cover-page member list, Table 4, and the §5.2 heading to match the Stage 3 author record. The other four members have already contributed their reflections. The figure of 199 tests in §3.4 still needs to be checked against the corresponding Stage 4 run. The Stage 3 review record for 18 November supports the two full offline test runs reported above. The original figure of 3,000 in §4.1 is the merged CI count reported by the team.

## Sources

- [Stage 3 author and responsibilities](docs/stage03/Stage03_Author_EN.md) · [Architecture decision](docs/architecture/adr/003-stage3-integration.md)
- [Trader and risk discussion checks](src/tradingagents/agents/stage3_guard.py) · [Voting and evidence rules](src/tradingagents/agents/stage3_voting.py) · [Handoff record](src/tradingagents/agents/stage3_portfolio.py)
- [Fixed-input graph and CLI replays](test/offline/test_stage3_full_pipeline.py) · [Trader action declarations in lists](test/offline/test_stage3_content_blocks.py) · [Approval and ledger tests](test/offline/test_stage3_approval_bridge.py)
- [18 November review and test results](docs/stage03/governance/review-memo.md) · [AI-use and human approval records](docs/ai-use-log.yaml), entries `AIU-2026-11-18-S3-TRADER-INSTRUMENT-TEST` and `AIU-2026-11-18-S3-TRADER-INSTRUMENT-FIX`.
