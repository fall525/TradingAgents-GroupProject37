# Stage 3 Architecture

The graph keeps the existing research, Trader, ordered risk discussion and Portfolio Manager structure. The guard wraps the Trader and risk nodes. Optional ballots and deterministic finalization finish before the existing handoff gate. No additional graph node is needed for saved receiving evidence or numerical approval.

The quality adapter prepares restricted report views without changing original reports or envelopes. Blank content is missing. A checker-failure marker excludes direct evidence, with missing-content and error rules taking precedence. Visible-text handling excludes tool and reasoning metadata. The action parser checks all explicit action lines, and ballot JSON rejects duplicate keys.

Before portfolio judgment, the receiving wrapper copies the validated receipt and risk dictionary. After judgment, it checks protected evidence and stores the copies under the existing risk dictionary's stage3_handoff key. The post-manager reader revalidates that record, including after JSON reload. The original pre-manager reader remains available.

The stage3_approval bridge maps the five manager ratings to the stock simulation. It validates explicit snapshots, rules, limits and any required review bound to the evidence and numerical inputs. graph.approve_result() returns that simulation. graph.approve_portfolio() uses the same validation and can apply an approved result to a supplied local AccountStore. Neither path places a broker order.

Shared repairs preserve public ownership while fixing prefetch cleanup, the upstream summary budget, Portfolio Manager fallback counting, SDK exception classification, CLI isolation and memory boundaries. The declared manifest identifies every affected file.

## State and authority

Stage 3 adds only stage3_control and stage3_vote as top-level state channels. The nested result record has version stage3.portfolio_record.v1. It is not inserted into model context. The Portfolio Manager remains the final advisory-decision writer. The approval outcome is separate from that decision and the Stage 3 receipt never grants execution authority.

Control v6, vote v4 and the portable graph marker remain in place. Run signatures include stage3_checks=interop-v2 so older pending work is not silently resumed under the strengthened checks.

## Context and budget boundary

Each role receives its standing constraints, supplied research, filtered report views, current proposal and relevant discussion. Ballots see the completed debate and frozen evidence basis. One local Stage 3 quality summary is appended. The separate upstream summary uses a conservative UTF-8 byte ceiling.

This integration does not implement full semantic context compaction or a complete input-token budget. Discussion depth and bounded ballot reasons limit portions of the workflow. Provider output limits do not establish an input budget. Those broader architecture requirements still need an agreed shared policy and acceptance evidence.
