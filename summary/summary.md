# Red-team benchmark: one page (v1.3)

**What it is.** Six checks, run on real data, that catch published CNS models making specific mistakes their
authors did not test for. A falsification gate: necessary, not sufficient. It prints where validity ends.

**1. Three published models, three structural failures.** Liley column: observed delta swing 4.40 dB, its own
equations give 0.113 dB, 28.0x short, and its 1/f moves the wrong way (12.9x, inverted). CMM_NMDA: delta 24 dB
below beta, f^-7. Costa 2016: delta +0.51 dB, alpha -0.40 dB, wrong direction. All three can be fitted; none
predicts at its published parameters.

**2. A foundation model that adds nothing.** Frozen CBraMod, 395 cases, 23,700 windows: within-case exponent
R2 0.608 against 0.553 for four band powers. Paired difference +0.128, p = 0.07, 78 held-out cases.

**3. The headline, after correction: the answer is decided by how the sample is built.** We first reported that
the sevoflurane response flips sign under propofol's effect-site lag. It does not: that comparison also changed
which epochs passed the maintenance mask (1273 against 1796 per case). Mask frozen, only the regressor changed:
delta -0.0463 to -0.0784 dB, EC50 0.3096 to 0.1475, attributable effect to zero. Magnitude, not direction.

**4. Most of the raw swing is not the drug.** 135 held-out propofol cases: only 23-37 per cent of the raw
within-maintenance band swing follows concentration. A model scored against a published raw target is scored
mostly against stimulation, co-administered drugs and noise.

**5. The baseline nobody checks.** The pre-induction minute is not clean awake cortex: every band rises 12-35 dB
at induction, the pre-induction exponent is 0.20, and 20-40 Hz rises least, arguing against muscle and pointing
to a low-power recording. Models referenced to that minute inherit a large random offset.

**6. Calibration: it passes what it should pass.** Synthetic arm, known drug share: recovers 0.53 at a true
0.51, refuses the null (-0.01), detects to a 2 per cent share at 200 epochs and 6 per cent at 25. Propofol arm,
same four checks: supported on all three targets, ratios 0.73, 0.93, 1.19 against the quintile reference, same
sign. The bias is stated: the quintile estimator recovers about 3x the true share at 5-10 per cent.

**What a buyer gets.** A harness that takes a recording with a concentration series and a target with its
source, and returns the raw, Emax and quintile estimators, the attributable share, the concentration window,
and a pass or fail on the estimator matching the target's estimand. Plus the report, its falsification table
and the code behind every number.

**What it does not claim.** Not mechanism, not diagnosis, not a certificate. A model that passes has not been
caught making these four mistakes on this data.
