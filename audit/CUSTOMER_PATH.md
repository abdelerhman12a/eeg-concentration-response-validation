# The customer path, in order

One recording, one dosing record, one prediction export, one run, one archive.

    # 1. Look at the file before converting anything
    cnseeg-audit edf --file recording.edf --channel "EEG Fpz-Cz"

    # 2. Build the epoch table, and the acquisition context that goes with it
    cnseeg-audit epochs --file recording.edf --channel "EEG Fpz-Cz" \
        --dosing dosing.csv --epoch-seconds 4 --band alpha --out epochs.csv

    # 3. Audit the model's predictions against it
    cnseeg-audit run --data epochs.csv --predictions predictions.csv \
        --context epochs.csv.context.json --provenance customer --out runs/audit

    # 4. Read it, then check it
    cnseeg-audit render --run-dir runs/audit
    cnseeg-audit verify --run-dir runs/audit

    # 5. Hand the reviewer one file
    cnseeg-audit bundle --run-dir runs/audit --include-inputs --out evidence.zip

What each step refuses, so the path is not a set of happy-path commands:

- `edf` refuses a truncated file, an unclosed recording, an EDF+D recording, a
  channel it cannot scale, and never invents a concentration.
- `epochs` refuses a dosing record that does not cover the recording, a partial final
  epoch it would have to drop silently, non-monotonic dosing, and a band past Nyquist.
- `run` matches a time-keyed prediction export by timestamp, refuses a missing or
  duplicated epoch and a tolerance wide enough to reach the next epoch.
- `verify` re-executes the run and compares every number and verdict, refusing when
  an input no longer matches its recorded hash.
- `bundle` refuses a directory holding a refused render, and says plainly when the
  archive it wrote cannot be re-executed by a reviewer.

`tests/test_customer_path.py` walks this whole chain in one test: it writes a
recording, builds the table, runs, renders, verifies, bundles, unpacks the archive
elsewhere, deletes the originals, and verifies again from the archive alone. It
found that `verify` could not rebuild a time-keyed prediction model, which is the
kind of break that only a chain test finds.
