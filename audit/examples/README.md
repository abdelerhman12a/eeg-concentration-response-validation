# A worked audit, start to finish

Three commands, no data, no account, no network. This is the whole product.

```bash
pip install -e .
cnseeg-audit example --out examples/customer
```

That writes the files a customer hands over:

    epochs.csv                 one row per epoch: case_id, t, ce, observed, artifact
    predictions.csv            their model's output, one row per epoch: case_id, prediction
    predictions_inverted.csv   the same model with its sign flipped
    SYNTHETIC.json             a marker saying the harness generated all of it

Audit the model:

```bash
cnseeg-audit run --data examples/customer/epochs.csv --predictions examples/customer/predictions.csv --out runs/customer --provenance customer --threshold 0.02 --clock-uncertainty 0
```

Expected: six cases submitted, six scored, no rejections, every gate PASS, exit 0,
and five artefacts in `runs/customer/`.

Six is the smallest default that gives every gate a verdict. Run the same example with
`--cases 3` and the two gates that lean on a resampling interval report INDETERMINATE,
because three units is a count whose coverage the harness measured and did not find
supporting a 95% interval; that run exits 4, not 0.

The same data with the inverted model:

```bash
cnseeg-audit run --data examples/customer/epochs.csv --predictions examples/customer/predictions_inverted.csv --out runs/inverted --provenance customer --threshold 0.02 --clock-uncertainty 0
```

Expected: `amplitude_sign` fails, the run exits non-zero, and the report says FAIL in
words rather than only in a JSON field.

`tests/test_readme_commands.py` reads the fenced blocks above, rewrites only the
paths, and runs them as written, so this page cannot drift from what the software
does.

## What this example does and does not show

It shows that the pipeline runs and that the file format is usable. It does **not**
show that the gates work on real EEG: the same code wrote the data and the grader, so
the pass is by construction. That is why `cnseeg-audit example` also writes
`SYNTHETIC.json` beside the tables: a run pointed at a marked directory is recorded as
synthetic evidence even if the caller passes `--provenance customer`, and the artefact
says so.

## Two things this example taught us, kept here rather than tidied away

- A lagged copy of the same model, 8 epochs behind, still passes every gate on this
  trajectory. The concentration ramp is slow enough that a small lag barely moves the
  response, so a lag is not a reliable negative control and is not shipped as one.
- `--threshold 0.02` is not a default to copy blindly. It is the maintenance threshold
  in concentration units per epoch, and `SPEC.md` says it comes from the customer's own
  epoch length and pharmacokinetics. On a 200-epoch case with the same trajectory the
  built-in default of 0.002 selects no epochs at all and the run reports zero cases
  scored, which is the behaviour `tests/test_run.py` pins down.
