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

## The clock, and why a run must state it

The recording's clock and the pump's clock are two different clocks. A dosing record
shifted by a minute still covers the recording, still interpolates cleanly, and still
produces a believable concentration-response curve, with every epoch attached to the
wrong concentration. Nothing downstream can notice, because every number looks valid.

So `run` will not report a verdict on a clock assumption the customer never made:

    cnseeg-audit epochs --file recording.edf --channel "EEG Fpz-Cz" \
        --dosing dosing.csv --out epochs.csv --clock-uncertainty 30
    cnseeg-audit run --data epochs.csv --predictions predictions.csv \
        --context epochs.csv.context.json --out runs/audit --clock-uncertainty 30

- `--clock-uncertainty S` states how far the two clocks may have disagreed. The epoch
  table records what that offset would move: how many epochs would change their
  concentration, and how many the shifted record would no longer cover.
- If that matters, the run withholds its verdict: the report opens with the reason, the
  uncertainty and the per-shift counts, says the gate outcomes below are what the
  harness measured and not a verdict, and the command exits 3.
- A run that says nothing about the clock is withheld too. Silence is not zero.
- `--clock-uncertainty 0` is a statement like any other: the customer is asserting the
  clocks are exact, and the run records that as their assertion, not as a measurement.
- `verify` answers with the run's own exit code. Reproducing a run is not passing it: a
  run that failed a gate verifies as a failure, one whose verdict was withheld verifies as
  withheld, and one that left a gate undecided verifies as undecided. The alternative let
  a CI job run `verify && release` and turn a failing run green by proving it reproducible.
- A finished run records a hash of the package source that produced it, and `verify`
  compares that hash before it compares any number: a run made by a different build is
  refused with the two hashes named, rather than compared as if the build did not matter.
  A version string is the same for a patched build as for a clean one, which is why the
  hash is of the files themselves.
- What the command exits with is what the run's own numbers justify: `0` every gate
  passed, `1` a gate failed, `2` nothing was judged because the table was refused, `3`
  the verdict is withheld, `4` the run finished but at least one gate was not
  decided, and `70` the harness itself failed - nothing was judged, and the error is a
  bug in this program rather than in the data or the model. A run with an undecided
  gate is not a pass, and a CI job that reads only the status code must not treat it as
  one.
- `cnseeg-audit sweep --clock-uncertainty S` answers the wider question: it rebuilds the
  table at each offset and re-runs every gate. A shift that changes no gate costs
  nothing; a shift that changes one, or that the record no longer covers, means no
  single alignment of the clocks can carry a verdict.

## Rendering a finished run

    cnseeg-audit render --run-dir runs/audit

Reads `runs/audit/gates.json` and nothing else, and writes
`runs/audit/rendered/report.md` and `runs/audit/rendered/report.html`. It runs no
gate and reads no data, so it is safe to run on a run someone else produced.

The document says only what the run established:

- a gate's colour is the status the gate recorded, never recomputed from the
  numbers, so a gate whose numbers look fine but failed stays red;
- a gate with no status, or a status this version does not know, is
  `NOT ASSESSED` in grey and is never green;
- there is no run-level pass. The page states how many gates were assessed and
  how many were not, so a run that assessed two of six cannot read as a pass;
- numbers print at full precision, because a rounded value can appear to meet a
  threshold it misses;
- the case counts (submitted, scored, rejected) sit beside the verdicts, and a
  synthetic run says so in its first line;
- the HTML is one file with no external request and nothing unescaped, and the
  same run renders to the same bytes.

The command exits 1 when any gate is unassessed, so a pipeline can gate on it.
It never overwrites a document it did not write: pass `--out-dir` to keep both.

## Verifying a run someone else produced

    cnseeg-audit verify --run-dir runs/audit [--inputs-dir where-the-files-are-now]

Re-executes the gates from the inputs and arguments the run recorded, and
compares every recorded number and verdict against the recomputed one. Exit 0
when it reproduces; exit 1 with the exact JSON path, the recorded value and the
recomputed value when it does not.

What it checks, and what it will not:

- Every numeric metric and every verdict, by path. A field it does not compare
  is a field nobody checks, so the test suite mutates each leaf in turn and
  requires the drift to be named.
- The input hashes the run recorded, so a run that no longer describes the data
  on disk is refused before any arithmetic happens. If the reviewer moved the
  files, `--inputs-dir` says where they are.
- That the run cannot loosen the rules it is checked by: only the customer's own
  maintenance threshold travels with a run. Any other non-default setting a run
  records is ignored, reported, and shows up as drift.
- It prints each threshold, its value and its origin, because verify cannot show
  a threshold was fair and a reader has to be able to judge that.
- It does not compute a margin to the threshold, and says so: thresholds are
  recorded as comparisons, not as numbers with a direction.

Agreement proves determinism in this environment, not portability and not
correctness. Identical bugs agree with themselves. The printed environment line
says which harness and Python did the re-execution.

## What this build does, in machine-readable form

    cnseeg-audit version --json

Names the run schema it writes and the versions it can read, the gates, the bands and
their edges, the spectral settings, the units it converts, the epoch-table columns, the
verdicts it can print, and what it refuses. Every entry is read from the code that does
the work, and the tests check each claim against that code, so a manifest cannot drift
into a promise the tool stopped keeping. Pin the version and fail a pipeline when it
changes.

## Before a run: what would fail

    cnseeg-audit doctor --file recording.edf --channel "EEG Fpz-Cz" --dosing dosing.csv \
        --predictions predictions.csv [--band alpha] [--microvolts]
    cnseeg-audit doctor --cohort cohort.json

Reports what the run would refuse, and writes nothing. It does not re-implement the rules:
it calls the same functions the run calls, in the same order, so it cannot pass something
the run then rejects. Exit 1 when the run would fail, with the same message the run would
give.

## Looking at a real recording before converting it

    cnseeg-audit edf --file recording.edf [--channel "EEG Fpz-Cz"]

Reads the EDF/EDF+ header the file declares and reports what is in it: records,
record duration, total duration, start time, every channel and its sampling rate,
and, for one channel, the sample count and range with the header's own physical
scaling. It writes no epoch table and runs no gate.

What it refuses, and why each refusal is the point:

- A file whose declared sizes do not match its bytes. A truncated recording that
  produced a shorter epoch table would be a plausible wrong answer.
- A header whose `header_bytes` is not exactly 256 + 256 per signal, because a
  reader that trusted it would take samples from the wrong offset.
- A recording whose record count is -1: EDF uses that for a file whose length was
  never fixed, so the number of epochs cannot be taken from the header.
- An EDF+D recording: its records are not guaranteed contiguous and the gaps live
  in annotations this reader does not yet apply, so its epochs would be mis-timed.
- A channel whose digital minimum equals its maximum, which cannot be scaled.

It also never invents concentration. An EEG file carries voltages; the
concentration-response gates need a concentration at every epoch. Without a dosing
record the command says the gates cannot run on this file, and the JSON sets
`gates_runnable: false` and `concentration: null`.

`epochs --microvolts` converts a channel given in mV or V to microvolts before measuring,
so the same signal written in either unit gives the same band power. A reader that
accepted both units without converting would report a number a million times too large
from one of them and look entirely plausible doing it. A channel whose unit is not a
voltage is refused rather than converted.

Units are reported, not assumed: a channel in mV says that one mV is 1000
microvolts, because band power read as microvolts when it is millivolts is a 60 dB
error no gate would catch.

## Building an epoch table from a recording and a dosing record

    cnseeg-audit epochs --file recording.edf --channel "EEG Fpz-Cz" \
        --dosing dosing.csv --epoch-seconds 4 --out epochs.csv

`dosing.csv` needs a time column (`time_s`, `t`, `seconds`) and a concentration
column (`ce`, `concentration`, `cp`). The table it writes is the one `run` reads:
`case_id, t, ce, observed, artifact`. Add a `subject_id` column and the interval
gates resample people instead of case IDs, which is the difference between an
interval quoted for four cases and one quoted for the two people they came from.

- `observed` is the epoch's root-mean-square amplitude in the channel's own units,
  and `artifact` is the harness's own outlier rule across the case, so an epoch
  flagged here is the epoch the gates would exclude.
- `ce` is linearly interpolated from the dosing record at each epoch midpoint, and
  the command prints that it is interpolated. It is a model of the drug level, not a
  measurement of it, and the table says so.
- No extrapolation. If the dosing record does not cover the recording's epochs, no
  table is built and the message names the range that is missing.
- No silent truncation. A recording that does not fill a whole epoch is refused
  unless `--allow-tail` is passed, and then the dropped seconds are printed.
- `--max-gap-seconds` refuses to interpolate across a gap in the dosing record
  longer than that. By default a gap is interpolated across, which is why the
  command says the column is interpolated.

### A cohort's verdict, and each case's

When a run holds more than one case, the report carries a second table: the same
gates run on each case alone. A pooled verdict is one number over every case, so a
cohort that is half passing would otherwise read as a pass.

When the cases disagree on a gate, the report says so, names the gate and the counts
of each verdict, and states that the pooled verdict is not the cohort's answer for
that gate. It does not vote, and it does not pick a winner: a majority of cases
passing is not a pre-specified rule, so the harness reports the split rather than
resolving it.

`verify` compares the per-case block too, so a case status edited after the run shows
up as drift.

### A cohort of recordings

    cnseeg-audit epochs --cohort cohort.json --out epochs.csv

`cohort.json` is a list of cases, each naming `case_id`, `recording`, `channel` and
`dosing`, optionally `band`, `relative` and `epoch_seconds`. One table comes out, with
one acquisition context per case.

Refused, rather than quietly handled:

- a duplicate case id, because two cases with one name cannot be told apart later;
- a case whose band, relative flag or epoch length differs from the cohort's, because
  a cohort whose cases were measured differently is not a cohort;
- any case that fails, named with its reason. A cohort is not shortened to the cases
  that worked, because a shorter cohort that looks complete is worse than an error.
- a case whose recording header disagrees with the cohort: a different prefilter,
  transducer, sampling rate or unit is a different signal, whatever the manifest says,
  and the error names the case and both values;
- the same recording under two case ids, which would count one patient twice;
- nothing is written when any of those happen, so a partial table cannot be mistaken
  for a finished one. Recordings in the cohort folder that the manifest never names
  are listed, because a forgotten file is a silently excluded case.

### Measuring a band instead of broadband amplitude

    cnseeg-audit epochs ... --band alpha [--relative]

`--band` measures a fixed band (delta 0.5-4, theta 4-8, alpha 8-13, beta 13-30,
gamma 30-45 Hz) with a Hann-windowed Welch periodogram over 2-second segments with
50% overlap, and `--relative` measures that band's share of total power.

The settings are fixed in the code and printed with the table, because a band power
computed with a different window or segment length is a different quantity and the
two cannot be compared.

A band that reaches past Nyquist for the channel's sampling rate is refused, not
reported: gamma on a channel sampled at 40 Hz is aliased noise folded back by the
sampler, not a low gamma rhythm, and a harness that printed it would be printing a
number nobody could measure.

### The acquisition context

`epochs` writes a sidecar next to the table, `<table>.context.json`: channel, unit
and its value in microvolts, sampling rate, the EDF prefilter and transducer
strings, the band and the spectral settings. Pass it to `run --context` and it
travels with the run into the report.

Two runs may be presented side by side only when that context matches.
`runschema.comparable` returns false, with the reasons, when the channel, unit,
rate, prefilter, band, epoch length or spectral settings differ, and when either
run records no context at all. A band power from a 1 Hz high-pass filter is not the
same quantity as one from a 0.1 Hz filter, however similar the numbers look.

### A prediction export keyed by time

If the predictions CSV has a time column (`t`, `time`, `time_s`, `seconds`), the
harness matches each epoch to a prediction by timestamp, not by row order. A
re-sorted, offset or short export paired by row order returns a plausible wrong
number, and that is the ordinary case in the wild.

- The tolerance is a quarter of the export's own median spacing unless
  `--time-tolerance` sets it, and the command prints which tolerance it used. A
  tolerance at or above half the epoch spacing is refused, because then one
  prediction could answer for a neighbouring epoch.
- After a successful match the command prints the largest gap between an epoch and
  the prediction it received, so a clock origin that is off by a fraction of an
  epoch is visible rather than assumed away.
- Refused: an epoch with no prediction inside the tolerance (named by its time), two
  predictions inside the tolerance of one epoch, and an export whose time range does
  not cover the table's. Filling any of those from a neighbour would invent a
  prediction.

Without a time column the export is paired by row order as before, which is correct
for an export the harness itself produced.

## Handing a run to a reviewer

    cnseeg-audit bundle --run-dir runs/audit [--include-inputs] [--out evidence.zip]

One archive: the run, its manifest, the credibility matrix, both reports, the
result of re-executing it, and a README that says how to check the lot. The same
run bundles to the same bytes, so a buyer and a reviewer compare one hash instead
of a folder.

- `--include-inputs` puts the input files under `inputs/`, and then a reviewer can
  unzip the archive anywhere and run `cnseeg-audit verify --run-dir .` with no
  access to the seller's machine. Without it the README says plainly that the
  gates cannot be re-executed from the archive.
- The README lists every member with its size and sha256, and says what the bundle
  cannot show: that the thresholds were fair, that the data means what the
  customer says, or that the gates are the right gates.
- `gates.json` and `manifest.json` travel byte for byte and can show the
  operator's directory layout; the README says so, and every derived file has
  paths reduced to file names.
- A run directory holding a refused render (`*.stale`) is not bundled: an archive
  carrying a page the harness itself withdrew is worse than no archive.

### What makes a run current

A run is a document with a version, not a bag of numbers.

- Every run carries `schema_version` and `harness_version`, and every gate
  record carries the status it reached, a reason sentence, and the origin and
  the concrete value of the threshold it was compared against, so a default the
  harness chose cannot pass for a tolerance the customer supplied.
- `run` records the sha256 of every file it read. `render` re-hashes those files
  before it draws anything. If one changed, it refuses and names the file: the
  run no longer describes the data on disk. A run that recorded no inputs says
  "Inputs not verified" rather than implying it checked.
- A run with no `schema_version`, or one this build does not know, is refused
  rather than read under newer rules.
- When a render is refused, any earlier document in that directory is renamed
  `report.md.stale`, so yesterday's page cannot sit there looking current. A
  document this command did not write is never touched.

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
