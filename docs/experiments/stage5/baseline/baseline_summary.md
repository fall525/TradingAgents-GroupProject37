# BAS-001 — Formal Audit-only Baseline Summary

## Runtime reliability and observed resource use

- Planned / actual cases: 6 / 6.
- Total logical LLM calls: 119.
- Total observed tokens: 1,487,303; input 1,071,925, output 415,378.
- Weighted usage coverage: 100.000000% (119/119 calls with known usage).
- Duration P50: 335.4563475000 seconds.
- Common boundary: `run_analysis_body_excluding_observer_io_v1`. Native Audit duration is retained separately in the CSV.

- success: 6; Case IDs: AAPL_2024-03-15, AAPL_2024-09-16, GOOGL_2024-03-15, GOOGL_2024-09-16, AMZN_2024-03-15, AMZN_2024-09-16.
- review_required: 0; Case IDs: none.
- failed: 0; Case IDs: none.
- interrupted: 0; Case IDs: none.

| Case | Run ID | Terminal | Rating | Calls | Input | Output | Total Tokens | Coverage | Duration (s) | Native Log | Derived Settlement | Alpha | Direction Hit |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | --- |
| AAPL_2024-03-15 | 00731bde4ee44541b86d263a30fcb67d | success | Underweight | 20 | 180508 | 69181 | 249689 | 100.000000% | 336.7746298000 | pending | resolved | -2.429066% | yes |
| AAPL_2024-09-16 | 2c641985683b4400bfbe57099f4d556a | success | Hold | 20 | 195185 | 79009 | 274194 | 100.000000% | 363.8102639000 | pending | resolved | 3.168180% | excluded/unavailable |
| GOOGL_2024-03-15 | 7f45949ff82d4c5aadcf0e07533f2459 | success | Underweight | 21 | 183316 | 74396 | 257712 | 100.000000% | 360.1292921000 | pending | resolved | 4.560636% | no |
| GOOGL_2024-09-16 | cf69547e0e0446e7997fcd60ea35cc2a | success | Underweight | 19 | 173133 | 60493 | 233626 | 100.000000% | 285.1764336000 | pending | resolved | 0.873881% | no |
| AMZN_2024-03-15 | efbd5540bfc7426fb4a873d87ce0f237 | success | Overweight | 19 | 166368 | 64934 | 231302 | 100.000000% | 310.8796006000 | pending | resolved | 0.319190% | yes |
| AMZN_2024-09-16 | 34218c41d2b64ada89cb782ef4ec08b2 | success | Hold | 20 | 173415 | 67365 | 240780 | 100.000000% | 334.1380652000 | pending | resolved | 3.338405% | excluded/unavailable |

## Investment decision quality (separate from runtime reliability)

- Derived settlement counts: {'resolved': 6, 'pending': 0, 'unscored': 0, 'unavailable': 0}.
- All six original native Decision Logs remain Pending. Derived Offline Settlement does not overwrite that status.
- directional_coverage: 4/6 = 66.666667%.
  Numerator Case IDs: ['AAPL_2024-03-15', 'GOOGL_2024-03-15', 'GOOGL_2024-09-16', 'AMZN_2024-03-15'].
  Denominator Case IDs: ['AAPL_2024-03-15', 'AAPL_2024-09-16', 'GOOGL_2024-03-15', 'GOOGL_2024-09-16', 'AMZN_2024-03-15', 'AMZN_2024-09-16'].
- directional_hit_rate: 2/4 = 50.000000%.
  Numerator Case IDs: ['AAPL_2024-03-15', 'AMZN_2024-03-15'].
  Denominator Case IDs: ['AAPL_2024-03-15', 'GOOGL_2024-03-15', 'GOOGL_2024-09-16', 'AMZN_2024-03-15'].
- Mean Alpha: 1.638538%; denominator 6.
  Included Case IDs: ['AAPL_2024-03-15', 'AAPL_2024-09-16', 'GOOGL_2024-03-15', 'GOOGL_2024-09-16', 'AMZN_2024-03-15', 'AMZN_2024-09-16'].

Hold contributes to resolved-case coverage and Mean Alpha, but not directional coverage numerator or hit-rate denominator. REVIEW is unscored; pending/unscored returns remain unavailable, never zero. Direction uses Alpha > 0 for Buy/Overweight and Alpha < 0 for Sell/Underweight.

## Provenance, compatibility and publication scope

Original: `861d522c397f91cdc2efc90b4e777059be204a3c`, declared version 0.6.0; accepted M5-A1/A2 passive Audit and M5-B1 request spelling compatibility. Provider/model, all four analysts, one Research/Risk round, 5 trading days, SPY, English, independent empty seeds and disabled Checkpoint are retained in the publication manifest with per-case archive identifiers and content hashes; raw evidence is retained offline and is not uploaded here.

These six cases were executed through the real TradingAgents Graph using the official DeepSeek API. Standardization used accepted B4/B5 results; no market data, settlement, Graph or LLM was executed during standardization or this publication preparation. No November 8, mock or smoke case is included. No costs or new quality metrics were added to BAS-001.

Metrics use the unchanged native baseline._metrics formula. This is BAS-001 metric and delivery-format compatibility, NOT a pass of native aggregate_baseline strict manifest validation. The manifest is explicitly an extended normalized schema. Original Timeout and configured Retry remain null; audit binding requires every native config field non-null. Native aggregation also reads original Pending logs and has no B5 Sidecar ingestion. The actual native invocation returned `ValueError: Invalid manifest fields`; its verification evidence is retained in the accepted offline M5-B6 archive.

Known unavailable values (actual SDK HTTP attempts/retries, technical fallback, application retries, immutable backend model revision) remain null/blank. The model alias deepseek-flash is dynamic. Price-vintage, historical data availability and experimental limitations are inherited from B4/B5.

For later Candidate comparison, use the same normalized columns, exact case_id pairing plus ticker/date checks, the common duration boundary, and the same holding/benchmark and quality formulas. Unpaired cases and unknown metrics must be retained. Candidate was not run or modified.

Six cases establish a fixed regression baseline; neither success nor alpha implies statistical significance, data completeness or future investment performance.

Repository data: [baseline_manifest.json](baseline_manifest.json) and [baseline_cases.csv](baseline_cases.csv). Raw Audits, Decision Logs, price snapshots, execution logs, normalization tools and delivery archives are retained offline; this directory contains only the three publication data files. Reproduction of the underlying evidence requires those archived inputs and tools, which are not asserted to exist in this repository.
