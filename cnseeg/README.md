# cnseeg - concentration-attributable EEG drug-effect validation

A command-line harness that takes an EEG recording with a drug concentration series and returns the
concentration-attributable effect on delta, alpha and the aperiodic 1/f exponent, with case-level
uncertainty and a pass/fail against a target you state. A model can be scored the same way without
any EEG file.

## Why

Published EEG drug-effect targets are usually stated as a raw p95 minus p5 across epochs. That number
mixes the drug effect with surgical stimulation, co-administered drugs, arousal and epoch-level
estimation noise. This tool reports three estimators: the raw swing, the swing implied by a fitted
Emax over the case's own concentration trajectory, and the difference between the top and bottom
concentration quintiles with epochs averaged inside each quintile. The last two isolate the part that
follows concentration, and their ratio to the raw swing is the correction the tool exists to report.

## Install and run

    python -m cnseeg.cli run --source vitaldb --cache /path/to/vital_files \
        --cases cases.csv --out outdir \
        --targets delta,alpha,exponent \
        --target delta=4.40 --target alpha=3.40 --target exponent=1.97 \
        --target-source "where the target comes from" --verdict-on raw

`cases.csv` needs `case_id` and `split` columns. Emax is fitted on `--fit-split` (default train) and
everything is scored on `--eval-split` (default test). Output is `report.json` and `report.pdf`.

Sources: `vitaldb` (a local directory of .vital files; never downloads), `csv` (EEG samples in a
column called `uv`, plus a concentration CSV with `time` and `ce`), `npy`, `edf` (needs mne).

## The model path

A model is scored without EEG by one of two routes:

1. `--model-csv spectra.csv` with columns `case_id`, `ce` and one column per target
   (`log_delta` / `log_alpha` / `exponent`, or `delta` / `alpha` / `exponent`). Each row is one
   simulated epoch at one concentration; the same three estimators run over those rows.
2. `--model-callable module:function`. The function is called once per case as
   `func(case_id, ce_array)` and returns a dict with keys `delta`, `alpha`, `exponent`, each an array
   the same length as `ce_array`, in dB relative to the model's own drug-free state.

The callable interface is the intended one for a simulator: sample the model at a concentration grid,
return the band change it predicts, and the harness treats it exactly like a recording.

## Status

Recording path: works end to end on VitalDB .vital files (demo below). The CSV and NPY loaders are
written and exercised; EDF needs `mne`, which is not installed here, so EDF is untested.
Model path: the CSV loader and the callable loader are written; the CSV path is exercised in tests,
the callable path is written but has not been run against a real simulator yet.

## Demo

`demo/report.pdf` and `demo/report.json` are a real run, not a fixture: 330 VitalDB propofol cases
(195 training, 135 held out), raw EEG read from the .vital files through this tool's own loader and
feature code.

    delta     raw +4.063 | emax +1.141 | quintile +1.111 | attributable/raw 0.37
    alpha     raw +3.179 | emax +0.823 | quintile +0.913 | attributable/raw 0.32
    exponent  raw +2.083 | emax +0.796 | quintile +0.682 | attributable/raw 0.36

All three pass their raw targets (the demo cohort is the cohort the targets were measured on, so that
is a self-consistency check, not a result). The result is the ratio: roughly a third of each raw
swing follows concentration.

## Method fixed by the config

5 s epochs, 0.5 Hz zero-phase high-pass, Hann periodogram, epochs rejected above 500 uV peak-to-peak
or 10 percent NaN; maintenance = |dCe/dt| < 0.002 ug/mL per epoch on the ke0-lagged concentration
series (ke0 0.26 /min); 1/f fitted over 1-40 Hz excluding 7-15 Hz; Emax four parameters with EC50
0.05-30 and Hill 0.3-6; uncertainty is a case-level cluster bootstrap (4000 draws), never epoch-level.
