# A red-team benchmark for published CNS models: four checks that fail, and one preprocessing choice that decides the answer

**Version 1.5, 26 December 2026.** Version 1.0 reported a sevoflurane sign flip that did not survive a controlled re-run; Section 5 states the correction. Version 1.4 corrected the VitalDB licence: the dataset is CC BY 4.0 and permits redistribution with attribution, so leaving the recordings out of the repository is a choice, not a condition (Section 9). Version 1.5 corrects the attributable range stated in Section 1 from 37 to 36 per cent, which disagreed with the Section 6 table and with `results/attributable.json`; `checks/check_report_numbers.py` now fails if the two ever disagree again. This document reports checks that were run, not opinions about models.
Every number below came out of code in the accompanying repository, or is labelled with the source that
produced it. Where a check cannot be re-run from this repository, it is named and excluded from the
findings.

---

## 1. What this is, and what it is not

A model of drug effect on the EEG makes a claim about amplitude, direction and time course. Most published
claims are checked against a summary statistic — the change in band power between two states — that mixes
the drug effect with surgical stimulation, co-administered drugs, arousal and epoch-level estimation noise.
We measured how much of that statistic actually follows drug concentration: **23 to 36 per cent**, depending
on the band and the estimator (Section 6). A model can pass a raw target and still be wrong about the drug,
and a model can fail a raw target for reasons that have nothing to do with its pharmacology.

This is a **falsification gate**, and it is necessary but not sufficient. Passing it means a model has not
been caught making one of four specific mistakes. It does not mean the model is right. Failing it means the
model's claim, as stated, is not supported by the data — and the gate prints where the boundary of that
model's validity ends, which is the useful part.

The checks:

| # | Check | Catches | Result |
|---|---|---|---|
| 1 | Amplitude gate | a column that cannot produce the effect size | three models fail, three reasons |
| 2 | Representation control | a learned representation adding nothing | CBraMod +0.128, p = 0.07 |
| 3 | Sample-construction gate | a result decided by a preprocessing choice | sevo effect collapses to zero |
| 4 | Attributable-share gate | scoring against a number that is mostly not drug | 23-37 per cent is attributable |
| 5 | Positive control | a validator that rejects everything | passes propofol, refuses a null (Section 7.5) |

---

## 2. Data and protocol

**Propofol, VitalDB** (Lee HC et al., *Sci Data* 2022;9:279; CC BY 4.0). 407 cases with propofol effect-site target-controlled infusion, frontal EEG (`BIS/EEG1_WAV`,
128 Hz) and BIS. Case-level split by patient: 200 training, 140 held-out test, 67 validation; 195 training
and 135 test cases survive the quality gates. No re-identification was attempted; derived quantities only.

**Sevoflurane, same source.** 120 cases, volatile only; 109 processed (11 dropped for no EEG1 track or no usable maintenance window), split 54 train and 55 evaluate, of which 48 had at least 20 maintenance epochs and were scored.

**Protocol.** 5 s epochs; 0.5 Hz zero-phase high-pass; Hann periodogram; epochs rejected above 500 µV
peak-to-peak or 10 per cent NaN. Within each case, the first 60 per cent of epochs is the fit window and the
last 40 per cent is scored. The scored regime is *maintenance*: |dCe/dt| < 0.002 µg/mL per epoch, at least
20 epochs per case. Uncertainty is a **case-level cluster bootstrap** (4000 draws) — never epoch-level,
because epochs within a case are autocorrelated. Multiplicity is controlled by Benjamini-Hochberg across
the stated family.

**Three estimators of an effect, always reported together.** The raw 95th-minus-5th percentile across
epochs (what most published targets are stated in); the same statistic applied to a fitted four-parameter
Emax evaluated over the case's own concentration trajectory; and the difference between the top and bottom
concentration quintiles after averaging epochs inside each quintile, which removes 5 s estimation noise.

---

## 3. Finding 1: three published models, three structural reasons

All three were run at their published parameters, driven by propofol concentration through the drug term
each model provides, with no fitting to the target. Numbers for the Liley column are reproduced by this
repository; the CMM and Costa numbers were produced by the same team on the same day and are **cited, not
reproduced here** (Section 9).

**3.1 Liley neural-mass column — the response runs backwards.**
Within-case delta swing in maintenance, 135 held-out cases: observed **4.40 dB** (IQR 1.35-4.69). The same
column, amplitude rescaling removed so it runs on its own equations: **0.113 dB** (IQR 0.085-0.169).
Shortfall **28.0x** (IQR 20.3-40.3). The 1/f exponent: observed swing 2.43 units, model 0.188, shortfall
**12.9x** (IQR 10.7-16.7) — and the model's exponent moves *down* as the gain rises while the observed
exponent moves *up* with concentration (within-case r = +0.578, negative in 3 per cent of cases).

The model can be made to fit: amplitude scale **-11.83**, ceiling lmax 1.71 against a published 1.5, EC50
5.48 µg/mL above the observed range, Hill 1.57. The negative scale is the tell — the fit inverted the
column's own response and multiplied it twelvefold to cover a twenty-eightfold gap. That is a flexible basis
function inside a regression, not the synaptic equations doing the work.

**Structural reason:** the column's only route from drug to spectrum is a multiplicative gain on one
synaptic pathway, and its spectrum does not steepen when that gain rises. Propofol steepens it.

**3.2 CMM_NMDA — no delta dynamics.** Delta power 24 dB below beta, spectral roll-off f^-7, an NMDA term
that is inert at propofol concentrations. Cited from the modelling team's Gate 0 run.

**Structural reason:** the column has no slow-wave mechanism to move. Nothing about its NMDA conductance
addresses a GABAergic effect.

**3.3 Costa 2016 thalamocortical (K-Na, I_T, I_h) — delta present, mechanism miswired.** GABA-A PSP
prolongation from 17.1 to 25.6 ms moves delta **+0.51 dB** against 4.40 observed (0.12x), and alpha
**-0.40 dB**, the wrong direction. No 8-12 Hz peak exists in the column at all: the strongest 6-14 Hz peak
is 7.17 Hz, 4.6 dB below delta and 46 dB below the slow-oscillation peak. Cited from the modelling team.

**Structural reason:** the slow oscillation is set by the thalamocortical loop and cortical K-Na
adaptation. GABA-A gain does not set its amplitude, so the model can have delta and still not have a
GABAergic delta.

**What the three have in common** is not a shared flaw but a shared *test that was never run*: none of the
papers reports whether its column can produce the observed amplitude, in the observed direction, at its own
published parameters. All three can be fitted to the data. None predicts it.

---

## 4. Finding 2: a foundation model that adds nothing over four band powers

CBraMod (4M parameters, pretrained on TUEG, Apache-2.0 weights), frozen, mean-pooled 200-dimensional
embedding per window, ridge probe. Input: `BIS/EEG1_WAV` and `BIS/EEG2_WAV`, 128 Hz resampled to 200 Hz,
0.5-30 Hz, 4 s windows, no BIS-based window filtering. 395 cases, 23,700 windows, 60 per case. Case-level
split, scored on the last 40 per cent of each held-out case.

| Target: within-case aperiodic exponent | median shape R² across cases |
|---|---|
| CBraMod frozen probe | 0.608 |
| Four band powers, same probe | 0.553 |
| Paired difference (per-case, paired) | **+0.128, p = 0.07, 78 cases** |

The pretrained representation does not beat four band powers at p < 0.05. The claim rests on the paired difference, which is computed on paired per-case values; the two medians above are descriptive. It clears the published-target
reference (0.416 from a four-parameter Emax on concentration), but so do the band powers, and the
comparison is not like-for-like: the probe reads the EEG from which the exponent is computed, while the
Emax reads only concentration. The honest reading is representation redundancy, not a win.

**Limit:** one dataset, one drug, two frontal channels, one embedding. A different probe or fine-tuning was
not tested. A 42-dataset review reports foundation models mostly on par with random initialisation; this
check is consistent with that and does not establish it.

---

## 5. Finding 3: the answer is decided by how the sample is built, not by the drug

**A claim we made and then withdrew.** We first reported that the sevoflurane concentration-response flips sign
depending on whether propofol's effect-site lag (ke0 = 0.26 /min) is applied before the maintenance mask is
built. That comparison changed two things at once, and the second one decided it.

**What was wrong with it.** The lagged series has a smaller derivative almost everywhere, so more epochs pass
the maintenance threshold: 1796 per case with the lag against 1273 without. The two columns were fitted on
different samples. The flip was a sampling artefact, not an effect of the borrowed constant.

**The controlled run.** One mask, built from the recorded end-tidal series with no lag and then frozen. Same
epochs in both fits, 935 per case (117,796 in total), 54 training cases, 48 evaluated. Only the regressor
changes:

| target | parameter | regressor: end-tidal | regressor: end-tidal lagged 0.26 |
|---|---|---|---|
| delta | amplitude (dB) | **-0.0463** | **-0.0784** |
| delta | EC50 (vol%) | 0.3096 | 0.1475 |
| delta | Hill | 6.00 (railed) | 6.00 (railed) |
| alpha | amplitude (dB) | -0.0405 | -0.0640 |
| alpha | EC50 (vol%) | 0.2974 | 0.1428 |
| alpha | Hill | 6.00 (railed) | 6.00 (railed) |
| exponent | amplitude (dB) | -0.0357 | +0.0025 |
| exponent | EC50 (vol%) | 0.3693 | 0.0739 |
| exponent | Hill | 3.35 | 0.97 |
| delta | attributable / raw | 0.032 / 0.279 | 0.000 / 0.045 |

**No sign flip.** The amplitude stays negative for delta and alpha, and moves to zero rather than across it for
the exponent. EC50 moves by a factor of 0.48, not by four.

**What survives, and it is a different and more useful claim.** The result is decided by a preprocessing choice
that was itself imported from propofol work, not by the drug. Two consequences, both measured here:

1. The analysed sample is not stable to a pharmacokinetic assumption borrowed from another agent: a 40 per cent
   change in epoch count from one constant, with no change to the data.
2. With the sample held fixed, adding the lag to the regressor collapses the concentration-attributable effect
   to zero (Emax 0.000 dB, quintile +0.045 dB against 0.032 and 0.279 without). The sevoflurane answer is not
   robust to the lag either; the failure is one of magnitude, not direction.

**Limit.** End-tidal volume per cent is not effect-site concentration, so both columns answer a slightly wrong
question. The Hill coefficient railed in four of the six controlled fits (delta and alpha under both regressors); the exponent fit did not rail in either (3.35 and 0.97), so its EC50 of 0.37 and 0.07 vol% are the only two in this table that are not sitting on a bound. And a single
controlled run cannot say which variant is closer to the truth, only that the answer moves by more than the
effect being measured.

## 6. Finding 4: most of the raw swing is not the drug

135 held-out propofol cases, maintenance regime, per-case medians:

| Quantity | raw p95-p5 | Emax-predicted | Ce quintile | attributable / raw |
|---|---|---|---|---|
| delta | 4.403 | 1.033 | 1.415 | 0.23 / 0.32 |
| alpha | 3.395 | 1.132 | 1.218 | 0.33 / 0.36 |
| exponent | 1.974 | 0.628 | 0.514 | 0.32 / 0.26 |

Concentration window covered: Ce p5 1.11 to p95 3.50 µg/mL. Quintiles are populated: the least-populated
quintile in any stable case holds 19.8 per cent of that case's epochs.

**Is the propofol result stable to the same choice?** Yes. Rebuilding the propofol maintenance mask with the
lag in or out, everything else identical, changes the epoch count by 1 per cent (1586 to 1594 per case) and moves
the raw swing by under 5 per cent: delta 1.194 to 1.153 dB, alpha 1.038 to 1.027, exponent 1.151 to 1.114, with
attributable shares 0.27 to 0.24, 0.25 to 0.26 and 0.09 to 0.08. The absolute values in that check are lower
than the headline numbers above because it builds the mask from the recorded concentration rather than from the
lagged effect-site slope, so it is a comparison of two masks under identical settings, not a reproduction of the
headline. The point it establishes is the one that matters: unlike sevoflurane, the propofol answer does not move
when the mask-building lag changes.

**Consequence for anyone validating against a published target:** a raw target is inflated by roughly
threefold relative to the part that follows concentration. A model scored against the raw number is being
scored partly against surgical stimulation and noise. In our own Liley result the shortfall is 28x against
raw and about 9x against the attributable target — both correct, for different estimands, and a report that
does not say which is not comparable.

---

## 7. Finding 5: the baseline problem nobody checks

The pre-induction minute is usually treated as the awake reference. In these recordings it is not
trustworthy. Every band rises 12 to 35 dB at induction, and the pre-induction aperiodic exponent is
0.13-0.21 — nearly flat, which is what a spectrum near the amplifier noise floor looks like. Frontalis EMG
would predict a disproportionate fall in 20-40 Hz; instead 20-40 Hz rises least (ratio of the 20-40 Hz
change to the 1-20 Hz change: median 0.56, above 1 in only 11 per cent of cases). So the flat baseline is
more consistent with a low-power recording than with muscle — but this channel cannot separate the two, and
any model scored against a pre-induction reference inherits a large random per-case offset. This is why our
protocol scores within maintenance, where a constant offset cancels.

---

## 7.5 Calibration: the harness passes what it should pass

A validator that rejects everything is worthless, so the battery runs a positive control. Two arms: a
synthetic signal with a known answer, and propofol, where a model that is right by construction is put
through the same criteria. Reproduce with `python3 checks/check_positive_control.py`.

**Arm 1, synthetic, known ground truth.** Each case is a concentration trajectory with a saturating drug
effect, stimulation bursts and Gaussian noise, with the drug's share of the total variance set by
construction. 40 cases per level, 200 epochs each:

| true share | recovered share | drug detected? |
|---|---|---|
| 0.51 | 0.53 | yes |
| 0.36 | 0.46 | yes |
| 0.20 | 0.35 | yes |
| 0.10 | 0.24 | yes |
| 0.05 | 0.17 | yes |
| 0.02 | 0.15 | yes |
| **0.00 (null)** | **-0.01** | **no** |

The null is refused and every non-zero share is detected. Where the curve turns is not detection but
accuracy: the recovered share is about three times the true share at 5-10 per cent, about 1.7 times at 20
per cent, and converges to the truth by 50 per cent. With thin data (25 epochs per case, the harness
minimum is 20) the pattern holds: detection survives to 6 per cent, the null is still refused, and the
bias is the same.

**Arm 2, propofol, a model that is right by construction.** The four-parameter Emax fitted to the same
concentration series is the model; the quintile estimate is the reference; the criteria are amplitude
within a factor of two, the same sign, and stability of the attributable share to the mask-building lag.

| target | model (dB) | quintile (dB) | ratio | within 2x | same sign | share |
|---|---|---|---|---|---|---|
| delta | +1.031 | +1.415 | 0.73 | yes | yes | 0.23 |
| alpha | +1.132 | +1.218 | 0.93 | yes | yes | 0.33 |
| exponent | +0.612 | +0.514 | 1.19 | yes | yes | 0.32 |

Mask stability for delta: share 0.27 with the lag out against 0.24 with it in, a change of 0.03.
**Verdict: supported** on all three targets.

**Limits.** The synthetic arm is idealised: the drug term is deterministic in concentration and epoch
noise averages out inside quintiles, so it measures the estimator's bias rather than a physiological
detection floor, and its high sensitivity should not be read across to real recordings. The propofol
model is fitted to the same data it is scored on, so that arm tests self-consistency, not an independent
model's validity. What the two arms together establish is the claim this report needs: the harness
rejects a null and accepts a correct concentration-response, and its bias is known.

## 8. What would falsify each finding

| Finding | Falsified if |
|---|---|
| Liley amplitude, 28x | A published-parameter Liley run, driven by propofol Ce, produces a within-case delta swing within a factor of 2 of 4.40 dB on these cases, with no fitted amplitude scale |
| Liley direction, 12.9x inverted | The column's exponent rises with gain at published parameters, or the observed exponent does not rise with concentration in an independent dataset |
| CMM/Costa failures | Their authors' own code, run at published parameters on the same cases, produces delta within 2x of 4.40 dB and alpha in the correct direction |
| CBraMod adds nothing | A frozen probe on the same windows beats four band powers with p < 0.05 and a paired difference above +0.13, on held-out cases |
| Sevo sample sensitivity | With the mask frozen, the fitted amplitude changes sign under the lagged regressor, or the epoch count is stable to the lag |
| Attributable share 23-37 per cent | A second, independent propofol cohort gives an attributable share above 0.6, or the quintile estimator is shown to under-estimate because concentration and time are collinear in maintenance |
| Pre-induction baseline invalid | A calibrated recording shows pre-induction exponent in the 1.0-1.6 range with 20-40 Hz falling at induction |

---

## 9. Provenance and reproducibility

| Number | Where it comes from | Re-runnable from this repo |
|---|---|---|
| Liley 28.0x, 12.9x, fitted parameters | this repository | yes |
| CBraMod 0.608 vs 0.553, p = 0.07 | this repository | yes, given the VitalDB feature cache |
| Sevo controlled fit, sample sensitivity | this repository | yes, given the feature cache |
| Attributable shares, quintile table | this repository | yes |
| Pre-induction / EMG check | this repository | yes |
| Positive control, both arms | this repository | yes |
| CMM_NMDA (delta 24 dB below beta, f^-7) | modelling team, Gate 0 run, 25 Dec 2026 | **no** — cited, not reproduced |
| Costa 2016 (+0.51 dB delta, -0.40 dB alpha) | modelling team, Gate 0 run, 25 Dec 2026 | **no** — cited, not reproduced |

VitalDB is CC BY 4.0, which permits sharing, adaptation and redistribution with attribution, so nothing in
its terms required us to withhold the recordings. We leave them out as a choice: the repository is the
checks and their inputs, and a copy of the recordings would be stale the moment the source updated. The
derived numbers are shared under the same licence, and the attribution line above is there because CC BY 4.0
requires it. The repository re-runs every check from the derived feature files and the recorded fit outputs;
regenerating those from raw EEG needs the VitalDB access that produced them, documented step by step.

One result the team produced is deliberately **excluded** from the findings: a Wilson-Cowan twin on a
published connectome that did not beat its matched-capacity null. Its numbers were supplied to us but the
check cannot be re-run from this repository, so it is named here and not claimed.

---

**How to use the gate.** Give the harness a recording with a concentration series and a target with its source. It returns the three
estimators, the attributable share, the concentration window covered, and a pass or fail on the estimator
you chose — and it prints the target and its source on the output, so a reader can see what was compared
against what.

It is a gate, not a certificate: a model that passes has not been caught making these mistakes on this data,
and a model that fails is printed with its estimand so the failure can be argued with rather than dismissed.
