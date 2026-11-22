# BAS-001 — Formal Candidate Summary

Candidate commit 6196d6c0979b50a790e087d1ace627b005a69188 was run on Windows using the same six case identities as Original.

## Runtime reliability and observed resource use

- Planned / selected terminal cases: 6 / 6.
- First pass: 2 successes and 4 failures. Each failed case succeeded on its single follow-up attempt.
- Selected cases: 126 logical calls and 1,396,094 observed tokens (963,207 input and 432,887 output).
- Selected usage coverage: 100.00% (126/126).
- All attempts: 10 runs, 162 logical calls, 1,616,771 observed tokens and 150/162 usage coverage.
- Common duration coverage is 5/6. Full-batch P50 remains unavailable. The CSV also records native Audit durations.
- success: 6. Case IDs: AAPL_2024-03-15, AAPL_2024-09-16, GOOGL_2024-03-15, GOOGL_2024-09-16, AMZN_2024-03-15, AMZN_2024-09-16.
- review_required: 0. Case IDs: none.
- failed: 0. Case IDs: none.
- interrupted: 0. Case IDs: none.

| Case | Run ID | Terminal | Rating | Calls | Input | Output | Total Tokens | Coverage | Common duration (s) | Native Log | Derived Settlement | Alpha | Direction Hit |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | --- |
| AAPL_2024-03-15 | 3ed79f5098da4d6bbfcf197667b5fe6d | success | Hold | 21 | 140992 | 62940 | 203932 | 100.00% | N/A | pending | resolved | -2.429066% | excluded |
| AAPL_2024-09-16 | 05a64caad79c4e44b5bfe1c4d27ea4d2 | success | Underweight | 25 | 184585 | 83033 | 267618 | 100.00% | 423.1117758000328 | pending | resolved | 3.168180% | no |
| GOOGL_2024-03-15 | e0de7ac1756042b4b891aedcea76a75a | success | Hold | 21 | 156299 | 66020 | 222319 | 100.00% | 301.96498099996825 | pending | resolved | 4.560636% | excluded |
| GOOGL_2024-09-16 | 23a1db3c195744ff95bd44747aee2d9c | success | Overweight | 19 | 163518 | 81701 | 245219 | 100.00% | 353.81966629999806 | pending | resolved | 0.873881% | yes |
| AMZN_2024-03-15 | c2c4ac7f44a04333b9b6dd2a13b99e64 | success | Hold | 19 | 165644 | 73612 | 239256 | 100.00% | 361.78033790003974 | pending | resolved | 0.319190% | excluded |
| AMZN_2024-09-16 | a3db4721f73048db8a606b1b76c8d067 | success | Overweight | 21 | 152169 | 65581 | 217750 | 100.00% | 312.0620120999811 | pending | resolved | 3.338405% | yes |

## Investment decision quality

Frozen B5 stock and SPY prices reproduce the five-trading-day derived settlement.
- Directional coverage: 3/6 = 50.000000%.
  Numerator case IDs: AAPL_2024-09-16, GOOGL_2024-09-16, AMZN_2024-09-16.
  Denominator case IDs: AAPL_2024-03-15, AAPL_2024-09-16, GOOGL_2024-03-15, GOOGL_2024-09-16, AMZN_2024-03-15, AMZN_2024-09-16.
- Directional hit rate: 2/3 = 66.666667%.
  Numerator case IDs: GOOGL_2024-09-16, AMZN_2024-09-16.
  Denominator case IDs: AAPL_2024-09-16, GOOGL_2024-09-16, AMZN_2024-09-16.
- Mean Alpha: 1.638538% across 6 resolved cases.
  Included case IDs: AAPL_2024-03-15, AAPL_2024-09-16, GOOGL_2024-03-15, GOOGL_2024-09-16, AMZN_2024-03-15, AMZN_2024-09-16.

Hold contributes to mean Alpha and the coverage denominator. Hit rate uses directional ratings only.

## Provenance and compatibility

The native aggregator validated all six selected run bindings using copies of the selected Audits and a temporary combination of the six individual Decision Logs. It reported six pending native settlements. The normalized publication applies the same metric functions to the derived B5 outcomes and common timing.

The first AAPL Audit needed an SDK retry-ceiling type normalization for validation. The manifest records both Audit hashes and all ten attempts, including first-pass failures.

The publication uses BAS-001.normalized.1. The native reader uses its schema-version-1 input. Observed HTTP attempts and SDK retries remain unavailable. The model alias is dynamic.

Repository data: [candidate_manifest.json](candidate_manifest.json) and [candidate_cases.csv](candidate_cases.csv).
