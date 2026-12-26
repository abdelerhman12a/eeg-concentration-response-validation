# Step log

Every step is one commit and one git tag, `step-NNN`. The tag is the restorable
version: `git checkout step-042` returns the tree to exactly that step.

| Step | What changed | Verified by |
|---|---|---|
| 001 | Installable `cnseeg-audit` package with a versioned CLI | `pytest tests/test_cli_smoke.py` (4 passed) |
