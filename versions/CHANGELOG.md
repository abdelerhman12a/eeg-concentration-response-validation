# Changelog

Every version of the report is kept as a numbered artefact in this folder, as a PDF and as extracted
text. Nothing is overwritten without a new number. Page counts and SHA-256 prefixes are recorded so a
copy can be checked against the one this changelog describes.

## v1.3 — calibration section (current)

File: `report-v1.3.pdf`, 9 pages, sha256 45df65f0c8f02c47.

Added Section 7.5, the positive control: a synthetic arm with a known drug share and a propofol arm on
VitalDB-derived fits, both scored by the same four checks. Verdict supported on all three targets
(amplitude ratios 0.73, 0.93, 1.19 against the quintile reference, same sign; attributable shares 0.23,
0.33, 0.32). Added `checks/check_positive_control.py` and `results/positive_control.json`. The provenance
table now lists the positive control as re-runnable from this repository. The closing "how to use the
gate" section was merged into Section 9 to keep the document from running long.

Why: every number up to v1.2 only rejected things. A validator that never passes anything has not been
shown to be a validator, so the calibration arm was needed before the report could claim it fails what
it should fail.

## v1.2 — corrections after review

File: `report-v1.2.pdf`, 8 pages, sha256 0026ecf97e8b79ff.

Three corrections. (1) The claim that the controlled sevoflurane fits "railed in all six" was wrong: four
of the six rail (delta and alpha under both regressors); the exponent fit rails in neither, at 3.35 and
0.97, and those two are now printed as the only non-bound estimates. (2) The propofol mask-sensitivity
check was added: rebuilding the maintenance mask with the lag in or out changes the attributable share
from 0.27 to 0.24, so the propofol result is stable to the same preprocessing choice that decided the
sevoflurane result. (3) Ranges were made consistent at two decimals (3.96 to 4.58, not 3.9 to 4.6).

Why: a reviewer check showed the rail count was stated from a partial read of the fit table, and the
mask-sensitivity question was the obvious next objection after v1.1.

## v1.1 — the withdrawal

File: `report-v1.1.pdf`, 7 pages, sha256 cf0ad35c65dde4c9.

The headline of v1.0 was withdrawn. v1.0 reported that the sevoflurane concentration-response flips sign
when a propofol effect-site constant (ke0) is used instead of the end-tidal series. The controlled re-run
changed two things at once, and the second one decided the result: the lagged regressor also changes which
epochs the maintenance mask selects. With the sample held fixed, the amplitude stays negative for delta
and alpha and moves to zero rather than across it for the exponent. The finding was restated as what it
actually is: the result is decided by a preprocessing choice imported from another drug, not by the drug.

Also in v1.1: case counts reconciled end to end (120 cohort, 109 processed after 11 dropped for no EEG1
track or no usable maintenance window, 54 train and 55 evaluate, 48 scored with at least 20 maintenance
epochs); medians and intervals labelled by what they estimate, with the paired difference named as the
quantity the claim rests on; the sevoflurane table printed to four decimals so the two-regressor
comparison is legible; a provenance table added naming which numbers are re-runnable here.

Why: a result that flips sign under a borrowed constant is not a result until the constant's effect is
separated from the sample's. It was not, so the claim came out.

## v1.0 — first complete draft

File: `report-v1.0.pdf`, 7 pages, sha256 50396b6601532e8b.

The five findings as first written: Liley amplitude 28.0x short (4.40 dB observed against 0.113 dB from
the column's own equations), the 1/f target 12.9x short and inverted, CBraMod's frozen probe at 0.608
against 0.553 (paired +0.128, p = 0.07), the sevoflurane sign flip as reported, the attributable share at
23-37 per cent, and the pre-induction baseline invalid. It also carried the sevoflurane claim that v1.1
withdrew.

Why it is kept: the withdrawal is only credible if the version that was wrong is still readable.
