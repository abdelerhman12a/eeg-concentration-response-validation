# Step log

Every step is one commit and one git tag, `step-NNN`. The tag is the restorable
version: `git checkout step-042` returns the tree to exactly that step.

| Step | What changed | Verified by |
|---|---|---|
| 001 | Installable `cnseeg-audit` package with a versioned CLI | `pytest tests/test_cli_smoke.py` (4 passed) |
| 002 | Measurement layer: p95-p5 swing, maintenance and artifact masks, quintile attributable share, Emax grid fit, first-order lag; deterministic synthetic benchmark with arms at 0.51/0.20/0.05/0.00 and a known ground-truth share | `pytest tests/test_metrics.py tests/test_synthetic.py` (17 passed) |
| 003 | Signed attributable share (bin means regressed on bin centres) and a concentration-decorrelated nuisance: a null arm now returns -0.00 median instead of a +0.15 floor | `pytest tests/test_null_arm.py` (50 seeds, median < 0.05, p95 < 0.10) |
| 004 | SPEC.md fixing the estimand, the epoch-table contract and every tolerance; schema validator that rejects a bad table with a reason | `pytest tests/test_schema.py` (8 passed) |
| 005 | Generator exposes the noise-free signal and its components; an independent regression on concentration verifies the label (null R2 p95 < 0.05 over 200 seeds) | `pytest tests/test_label.py` (4 passed) |
| 006 | Model adapters: Emax, linear, null, lagged and a wrapper for a customer's own Python function, with shape validation | `pytest tests/test_models.py` (7 passed) |
| 007 | Amplitude/sign and attributable-share gates over the benchmark, each stating its question, its numbers and its threshold; both use a signed top-minus-bottom concentration change, because a p95-p5 swing can never be negative and would let a sign-flipped model pass | `pytest tests/test_gates.py` (9 passed) |
| 008 | Mask-sensitivity and lag-sensitivity gates: stricter maintenance threshold and stricter artifact rule, epoch attrition, share retained under a borrowed lag | `pytest tests/test_gates.py` (12 passed) |
| 009 | Positive-control gate: calibrates the estimator on arms with a known share, refuses the null arm, names the detection limit and the worst recovery error; model-independent by construction | `pytest tests/test_gates.py` (16 passed) |
| 010 | V&V 40 style credibility matrix: each gate mapped to one credibility factor, a pass buys its level and a fail buys zero, plus a validity-boundary section built from the run's own numbers; explicitly not a regulatory claim | `pytest tests/test_vv40.py` (7 passed) |
| 011 | Separated an arm's design setting from its reference value in the spec, the data and the positive-control gate: the 0.51 arm recovers at 0.855 because those are different quantities, and recovery is now asserted against the reference, never the design setting | `pytest tests/test_reference.py` (5 passed) |
| 012 | V&V 40 matrix reworked after the round-3 critique: activity rigor and gate outcome are separate fields, validation and applicability are `not_assessed` without a customer context of use, no overall verdict is emitted | `pytest tests/test_vv40.py` (9 passed) |
| 013 | Provenance manifest: sha256 of every input and output, argv, config, python and platform, git commit; a missing file is never recorded as present | `pytest tests/test_manifest.py` (5 passed) |
| 014 | End to end: `cnseeg-audit demo` runs every gate on the benchmark and writes gates.json, credibility_matrix.json, report.md, a self-contained report.html with no external request, and manifest.json | `pytest tests/test_demo.py` (7 passed) |
| 015 | The README claimed the report was 9 pages when v1.4 is 8; fixed, and a new `checks/check_docs_consistency.py` now fails whenever a stated page count or version disagrees with the file | `python3 checks/check_docs_consistency.py` (PASS) and `bash run_all.sh` (exit 0) |
| 016 | README for the harness: what it does, the six gates and when each fails, what it writes, what it does not claim; tests keep the README's gate list and output list in step with the code | `pytest tests/test_readme.py` (5 passed) |
| 017 | The matrix states its own gaps: real-world validation evidence absent, factors not assessed, model-risk tier unknown; driven by a `synthetic_only` flag that defaults to true so a customer run must opt in | `pytest tests` (97 passed) |
| 018 | Customer path, part one: a CSV epoch table loader and a prediction model that matches by case id and fails loudly on a missing or short column; models now receive the case id | `pytest tests/test_adapters.py` (6 passed) |
| 019 | `cnseeg-audit run`: the customer path end to end. Their epoch table, their model (CSV predictions or built-in), rejected cases named with the reason, a real run marked not synthetic, and the SPEC note that the maintenance threshold is per epoch and theirs to set | `pytest tests/test_run.py` (6 passed) |
| 020 | Survivorship and provenance, from the round-4 critique: submitted/scored/rejected counts in the result set and the report, zero scored cases exits non-zero, a case without a prediction for every epoch is rejected by name, and `--provenance customer` must be declared rather than inferred from being pointed at a CSV | `pytest tests/test_run.py` (9 passed) |
| 021 | JSON Schemas for the result set and the credibility matrix, plus a dependency-free validator (`cnseeg_audit/jsonschema.py`) limited to the keywords the schemas use; a customer's quality system can now check the artefact instead of trusting it | `pytest tests/test_schemas.py` (5 passed) |
