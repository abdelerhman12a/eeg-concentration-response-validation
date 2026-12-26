# Step log

Every step is one commit and one git tag, `step-NNN`. The tag is the restorable
version: `git checkout step-042` returns the tree to exactly that step.

| Step | What changed | Verified by |
|---|---|---|
| 001 | Installable `cnseeg-audit` package with a versioned CLI | `pytest tests/test_cli_smoke.py` (4 passed) |
| 002 | Measurement layer: p95-p5 swing, maintenance and artifact masks, quintile attributable share, Emax grid fit, first-order lag; deterministic synthetic benchmark with arms at 0.51/0.20/0.05/0.00 and a known ground-truth share | `pytest tests/test_metrics.py tests/test_synthetic.py` (17 passed) |
