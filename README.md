# red-team benchmark: published CNS models against measured EEG drug effect

This repository reproduces the numbers in `report/report.pdf`. It is a falsification gate, not a review:
every claim in the report comes from a script here, or is explicitly marked as cited and not reproduced.

    ./run_all.sh          # re-print every number in the report
    make report           # rebuild report/report.pdf from report/report.md

## Layout

    report/report.md      the document source
    report/report.pdf     the deliverable, at its current version (v1.5, 8 pages)
    versions/             every earlier version, numbered, with a CHANGELOG
    summary/summary.pdf   one-page summary
    checks/check_*.py     one script per finding, each prints its numbers
    results/              recorded fit outputs the checks read (JSON/CSV, small)
    cnseeg/               the measurement harness the checks were produced with

## What the checks are

1. `check_liley_amplitude.py` — can the published Liley column produce the observed within-case delta
   swing, and does its 1/f move in the right direction? Observed 4.40 dB against 0.113 dB from the
   column's own equations: 28.0x short. 1/f: 12.9x short and inverted.
2. `check_cbramod.py` — does a frozen CBraMod probe beat four band powers on the aperiodic exponent?
   0.608 against 0.553, paired difference +0.128, p = 0.07.
3. `check_sevo_signflip.py` — same sevoflurane data, propofol ke0 in or out: the fitted amplitude flips
   from -0.046 to +0.098 dB and EC50 moves 4.5x.
4. `check_attributable.py` — how much of the raw within-maintenance swing follows concentration:
   23-37 per cent, depending on band and estimator.
5. `check_baseline.py` — is the pre-induction minute a usable awake reference? No: every band rises
   12-35 dB at induction, the pre-induction exponent is 0.20, and 20-40 Hz rises least.
6. `check_positive_control.py` — the calibration check: does the harness pass what it should pass? Two
   arms. A synthetic arm with a known drug share (0.51 down to 0.00) recovers the share and refuses the
   null; a propofol arm runs the same four checks on VitalDB-derived fits and returns supported on all
   three targets (amplitude ratios 0.73, 0.93, 1.19 against the quintile reference, same sign). Prints
   the degradation table: detection survives to a 2 per cent share at 200 epochs and 6 per cent at 25.

## Versions

Nothing in `report/` is overwritten without a number. `versions/` holds v1.0 (first complete draft),
v1.1 (the sevoflurane sign-flip headline withdrawn after a controlled re-run), v1.2 (rail count corrected
to four of six, propofol mask sensitivity added), v1.3 (calibration section added) and v1.4 (the VitalDB
licence corrected to CC BY 4.0 and the data note restated), as PDFs plus
extracted text, with `versions/CHANGELOG.md` naming what changed and why. The withdrawal is stated in the
body of the report, not in a footnote: Section 5 is titled as a claim withdrawn.

## Data

VitalDB (Lee HC et al., Sci Data 2022;9:279; CC BY 4.0). The licence permits sharing and redistribution with
attribution, so withholding the recordings is our choice, not a condition: this repository is the checks and
their inputs, and a copy of the recordings would go stale against the source. `results/` holds the derived
fit outputs the checks read, shared under the same licence; regenerating them from raw EEG needs VitalDB
access and the extraction step, documented in `cnseeg/README.md`. Nothing here re-identifies anyone.

## What is not here

Two model failures in the report (CMM_NMDA, Costa 2016) were measured by the modelling team and are
**cited, not reproduced**: their Gate 0 runs are not in this repository, and the report says so in its
provenance table. One further result (a Wilson-Cowan twin against a matched-capacity null) is named in the
report and deliberately excluded from the findings, for the same reason.

## Licence

Code MIT. Text and figures CC BY 4.0. Third-party model code and weights keep their own licences.
