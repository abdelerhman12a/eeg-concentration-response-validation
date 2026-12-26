# cnseeg-audit

A bring-your-own-data audit harness for models and indices that claim a drug
effect on the EEG.

You bring recordings reduced to one row per epoch and your own model or index.
The harness runs six falsification gates over them and writes a result set, a
credibility matrix, a report you can hand to someone, and a provenance manifest
that hashes every input and output. It runs on CPU, offline, with no account, no
network call and no dataset licence beyond the one you already hold.

    pip install -e .
    cnseeg-audit demo --out runs/demo
    cnseeg-audit demo --out runs/negative --amplitude -6   # a model with the sign flipped

The demo uses a synthetic benchmark, so it needs no data at all. The same
commands work on a customer table; `SPEC.md` defines it.

## The gates

| gate | question | fails when |
|---|---|---|
| `amplitude_sign` | can the model produce the observed swing, in the observed direction, at its own parameters? | the predicted change is outside a factor of two of the observed one, or has the opposite sign |
| `attributable_share` | how much of the raw swing follows concentration, and is the model scored against that part? | the model's swing is not within a factor of two of the concentration-following part |
| `mask_sensitivity` | does a preprocessing choice move the answer more than the effect? | the share moves by more than 0.20 when the maintenance threshold or artifact rule changes |
| `lag_sensitivity` | does a pharmacokinetic lag borrowed from another agent survive as a regressor? | less than half the attributable share survives the lag |
| `positive_control` | does the harness pass what it should pass and refuse a null? | the null arm is detected, or a known share is recovered outside tolerance |
| `awake_baseline` | is a pre-induction window a usable awake reference? | the awake swing is larger than the maintenance swing |

Each gate reports the numbers it measured, the threshold it was compared
against, and one of `pass`, `fail` or `indeterminate`. No gate reports a verdict
it did not measure.

## What it writes

    gates.json                every gate, its numbers and its thresholds
    credibility_matrix.json   an ASME V&V 40 style evidence map
    report.md                 the same thing as a document
    report.html               one self-contained file, no external request
    manifest.json             sha256 of every input and output, argv, code commit

## What it does not claim

- Not a regulatory submission, and not a credibility verdict. The matrix maps
  evidence to V&V 40 factors; validation and applicability stay `not_assessed`
  until a customer supplies a context of use, because synthetic data cannot
  establish them.
- Not a clinical claim. It says where a model's claim stops holding; it does not
  say what a clinician should do.
- Not a data licence. Nothing here redistributes recordings.

## Status

Engineering evidence, version 0.1.0. `SPEC.md` fixes the epoch table, the
estimand and every tolerance with the reason for it. `STEPS.md` is the change
log, one row per commit, each tagged `step-NNN`.
