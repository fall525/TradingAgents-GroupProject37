# Stage 3 Requirement Trace Matrix

The current registry is `stage3.requirements.v2`. The table maps implemented requirements to their enforcing components and offline verification.

| Requirement | Applicability | Enforcing component | Offline evidence | Runtime monitor |
| --- | --- | --- | --- | --- |
| S3-F-1 | always | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py` | Input and proposal validation before committed state |
| S3-D-1 | always | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py`, `test/offline/test_stage3_graph.py` | Turn records and risk fingerprint |
| S3-V-1 | voting_enabled | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py` | Ballot order and completed debate count |
| S3-V-2 | voting_enabled | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_state_integrity.py` | Tally and VOTE_TIE error |
| S3-Q-1 | always | `src/tradingagents/agents/stage3_quality.py` | `test/offline/test_stage3_quality.py`, `test/offline/test_stage3_compatibility.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py` | Effective quality and report exclusion |
| S3-Q-2 | voting_enabled | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_compatibility.py` | Evidence mode, policy and portfolio review flag |
| S3-Q-3 | always | `src/tradingagents/agents/stage3_quality.py` | `test/offline/test_stage3_compatibility.py` | Envelope validation and explicit absence classification |
| S3-H-1 | always | `src/tradingagents/agents/stage3_portfolio.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py`, `test/offline/test_stage3_portfolio.py`, `test/offline/test_stage3_examples.py` | READY control in both routes and FINALIZED valid vote when voting is enabled |
| S3-O-1 | voting_enabled | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_compatibility.py` | Evidence Mode, Evidence Quality and Portfolio Review Required sections |
| S3-R-1 | always | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_graph.py`, `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py` | Saved state, evidence policy and version checks |
| S3-I-1 | always | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py`, `test/offline/test_stage3_quality.py`, `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py` | Input, risk, proposal, quality and vote digests |
| S3-COST-1 | voting_enabled | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py` | Scripted call counts and deterministic finalizer |
| S3-SHARED-1 | always | `tools/apply_stage03.py` | `test/offline/test_stage3_shared_config.py`, `test/offline/test_stage3_patch_portability.py` | Clean-tree applicability check and preservation of independent configuration |
| S3-AUDIT-1 | always | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_runtime_contract.py`, `test/offline/test_stage3_latest_compatibility.py` | Physical callbacks, optional observation and preserved terminal exceptions |
| S3-H-2 | always | `src/tradingagents/agents/stage3_portfolio.py` | `test/offline/test_stage3_approval_bridge.py` | Versioned receiving record survives portfolio judgment and saved-state reload |
| S3-A-1 | always | `src/tradingagents/agents/stage3_approval.py` | `test/offline/test_stage3_approval_bridge.py` | Completed judgment, explicit valid inputs and matching accepted review when required govern approval |
| S3-TEXT-1 | always | `src/tradingagents/agents/stage3_text.py` | `test/offline/test_stage3_content_blocks.py` | Visible text is required and hidden or empty metadata cannot become a committed reply |
| S3-E2E-1 | always | `src/tradingagents/agents/stage3_approval.py` | `test/offline/test_stage3_full_pipeline.py` | Actual graph and CLI paths connect reports, research, risk, approval and audit |

Registry lifecycle, source anchors, applicability and dependency metadata are checked by `test/offline/test_stage3_requirement_metadata.py`. Existing structural checks remain covered by `test/offline/test_stage3_governance.py`.

## Cross stage integration evidence

| Boundary assertion | Implementation | Offline evidence |
| --- | --- | --- |
| Empty and checker-failed evidence is not healthy | stage3_quality.py | test_stage3_cross_layer_quality.py |
| Visible content and strict ballot JSON | stage3_text.py, stage3_guard.py and stage3_voting.py | test_stage3_content_blocks.py |
| Saved receipt remains valid after portfolio judgment | stage3_portfolio.py and trading_graph.py | test_stage3_approval_bridge.py |
| Explicit inputs and any required accepted bound review govern approval | stage3_approval.py | test_stage3_approval_bridge.py |
| Exact types, finite values and both-direction amount limits | portfolio_review/approval.py | test_portfolio_approval_boundaries.py |
| Quality staging and summary lifecycle | guardrails/wrap.py and render.py | test_quality_audit_lifecycle.py |
| Runtime classification and run isolation | reliability.py, portfolio_manager.py and CLI runtime | test_m1_reliability.py and test_cli_run_isolation.py |
| Approval counts remain separate from advisory outcome | cli/audit.py | test_portfolio_approval_audit.py |

These cases extend the integration coverage recorded in the requirement registry. Final execution results are in the delivery manifest.
