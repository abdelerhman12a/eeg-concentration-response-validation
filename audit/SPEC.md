# cnseeg-audit: the estimand and the input contract

Two things have to be fixed before any audit code exists, or the harness ends up
measuring whatever its implementation happens to compute.

## 1. The epoch table

One row per epoch. This is the only input the harness accepts, and every
customer adapter produces it.

| column | unit | required | meaning |
|---|---|---|---|
| `case_id` | string | yes | one recording, one subject; never reused across subjects |
| `subject_id` | string | no | the person the case belongs to. When the column is present the interval gates resample subjects instead of case IDs and quote coverage for the number of subjects, because one person split across several case IDs would otherwise count as several people. A case whose rows name two subjects is refused |
| `t` | seconds | yes | epoch centre, strictly increasing within a case |
| `ce` | ug/mL (propofol) or vol% (volatile) | yes | the concentration the model was driven by, at the epoch |
| `observed` | dB | yes | the measured effect: the band power or index under audit, in dB |
| `artifact` | 0/1 | no | 1 marks an epoch the customer's own pipeline rejects |
| `awake` | dB | no | a pre-induction reference, if one exists |
| `prediction` | dB | no | the model's own output, if it was exported per epoch |

**The maintenance threshold is per epoch and the customer sets it.** The
default is 0.002 concentration units per epoch, which suits 5 s epochs and a slow
target-controlled infusion. A case with a faster ramp satisfies it on zero epochs,
and the run then reports `cases: 0` with every gate `indeterminate` rather than
pretending to have scored something. Pass `--threshold` computed from the
customer's own epoch length and pharmacokinetics.

Rules: a case has at least 20 epochs after masking, `ce` is positive, `t` is
strictly increasing, and no value is NaN or infinite. A case that breaks a rule
is rejected with the reason, never silently dropped.

## 2. The estimand

**Raw swing**: p95 minus p5 of `observed` across the scored epochs. This is the
number most published targets are stated in.

**Attributable share**: the effect is averaged inside five concentration bins
(equal counts, not equal widths), the five bin means are regressed on the five
bin centres, and the fitted change across the observed concentration range
(p95 minus p5 of `ce`) is divided by the raw swing.

    share = slope(bin means ~ bin centres) * (ce_p95 - ce_p5) / raw_swing

Properties the definition is chosen for:

- it is **signed**: positive means the effect rises with concentration. A
  max-minus-min share cannot be negative, so on a null signal it returns a floor
  of about 0.15 and reports an effect that is not there. That is why it is not
  used.
- it is **unbiased at the null**: across 50 seeds the null arm's median is
  -0.001 and its 95th percentile is +0.033.
- it uses **bin means, not a fitted curve**: a four-parameter Emax fitted to the
  same epochs can always find structure in noise, which is the failure the gate
  exists to catch.

**Synthetic-only flag.** A result set carries `synthetic_only`. The demo sets it
true and the matrix then states in its own artefact that real-world validation
evidence is absent. A customer run must set it false, and the absence of the
flag is treated as true, because the safe default is to assume no real evidence.

**Emax swing** (used only for the amplitude gate, never for the share): a
four-parameter Emax fitted on a fixed grid with the amplitude and offset solved
in closed form, evaluated across the scored concentration range.

## 3. Tolerances

| quantity | tolerance | why |
|---|---|---|
| null arm, median share | within 0.05 of zero | a null must not produce an effect |
| null arm, 95th percentile | below 0.10 | the detection floor of a run |
| designed share recovery | within 0.15 of the arm's ground truth | noise at the stated epoch count |
| amplitude ratio | inside 0.5 to 2.0, same sign in at least 80 per cent of cases | a factor of two is the smallest band a reviewer accepts as "the right order" |
| mask sensitivity | share moves by at most 0.20 | less than the effect being measured |
| lag sensitivity | at least 50 per cent of the share survives | a borrowed constant must not decide the answer |

Ground truth for a synthetic arm is the estimand computed on the noise-free
signal, aggregated across the arm. The benchmark label is therefore the same
quantity the estimator computes, evaluated where no noise exists; a separate
test verifies the generator against an independent regression, so the label is
not merely the estimator agreeing with itself.

**An arm's name is its design setting, not its expected value.** The arm called
0.51 mixes a drug component and a nuisance component at a 0.51 weight; the share
of the raw swing that the estimand then measures on that mix is a different
number, and for this generator it is about 0.85. Both are reported: the design
setting is what was generated, the reference value is what the estimand should
return. Reading 0.85 as a 1.7x recovery error would be reading the wrong
quantity, and a report that printed only the design setting would hide the
difference. Recovery is therefore always asserted against the reference value,
never against the design setting.
