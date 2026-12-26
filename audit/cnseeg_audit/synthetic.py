"""Deterministic synthetic EEG-effect benchmark.

The benchmark exists so the gates can be exercised, and their behaviour
audited, without any clinical data. Each arm is a set of cases generated with a
known drug share: the fraction of the raw swing produced by the
concentration-driven component, computed on the noise-free signal. The gates
must recover that share from the noisy signal, and must refuse the null arm.
"""
from __future__ import annotations

import numpy as np

from .metrics import attributable_share, emax

DRUG_PTP = 6.0        # dB, range of the drug-driven component before mixing
NUISANCE_PTP = 4.0    # dB, range of the stimulation/arousal component
ARMS = (0.51, 0.20, 0.05, 0.00)


def _unit_range(x):
    x = np.asarray(x, dtype=float)
    lo, hi = np.percentile(x, [5, 95])
    if hi - lo < 1e-9:
        return np.zeros_like(x)
    return (x - lo) / (hi - lo)


def generate_case(rng, share, epochs=400, artifact_rate=0.02):
    """One case. `share` is the drug share of the raw swing, 0.0 to 1.0.

    The concentration trajectory rises slowly across the case (0.6 to 3.0 ug/mL)
    so that the maintenance window, the fit window and the scored window all
    carry concentration leverage. A customer run uses its own trajectory; the
    benchmark only has to be well posed enough to exercise the gates.
    """
    t = np.arange(epochs) * 5.0
    frac = np.linspace(0.0, 1.0, epochs)
    ce = 0.6 + 2.4 * frac + 0.12 * np.sin(2.0 * np.pi * np.arange(epochs) / 90.0)
    ce = ce + rng.normal(0.0, 0.004, epochs)
    ce = np.clip(ce, 0.05, None)

    drug = _unit_range(emax(ce, 2.2, 2.5)) * DRUG_PTP

    # Many small stimulation bursts rather than a few large ones: with a handful
    # of big bursts the concentration bins differ by chance and manufacture an
    # attributable share in the null arm, which would flatter the harness.
    stim = np.zeros(epochs)
    for _ in range(max(8, epochs // 25)):
        k = int(rng.integers(0, max(1, epochs - 25)))
        width = int(rng.integers(6, 20))
        stim[k:k + width] += rng.uniform(0.4, 1.2)

    # Mean-reverting drift, not a random walk: a monotone drift would correlate
    # with the concentration ramp and manufacture an attributable share in the
    # null arm, which is the artefact the gates exist to catch.
    drift = np.zeros(epochs)
    for i in range(1, epochs):
        drift[i] = 0.3 * drift[i - 1] + rng.normal(0.0, 0.6)

    nuisance = _unit_range(stim + drift) * NUISANCE_PTP

    # De-correlate the nuisance from the concentration curve. Real surgical
    # nuisance does correlate with time, and that correlation is one of the
    # things the gates exist to expose; but a benchmark arm whose ground truth
    # is "no drug effect" has to carry no concentration information at all, or
    # its own sampling noise becomes a fake attributable share.
    f = np.linspace(-1.0, 1.0, epochs)
    design = np.column_stack([np.ones(epochs), f, f ** 2, f ** 3, emax(ce, 2.2, 2.5)])
    beta, *_ = np.linalg.lstsq(design, nuisance, rcond=None)
    nuisance = nuisance - design @ beta + float(np.mean(nuisance))
    noise = rng.normal(0.0, 0.35, epochs)

    raw = share * drug + (1.0 - share) * nuisance
    observed = raw + noise
    artifact = rng.random(epochs) < artifact_rate
    awake = rng.normal(0.0, 0.5, 40)

    return {
        "t": t,
        "ce": ce,
        "observed": observed,
        "noise_free": raw,
        "drug_component": share * drug,
        "nuisance_component": (1.0 - share) * nuisance,
        "awake": awake,
        "artifact": artifact,
        "true_share": float(attributable_share(ce, raw)),
        "design_share": float(share),
        "share_setting": float(share),
    }


def generate_arm(seed=42, share=0.51, n_cases=4, epochs=200, prefix="syn"):
    """A seeded arm: `n_cases` cases all generated at the same drug share."""
    rng = np.random.default_rng(seed)
    cases = []
    for i in range(n_cases):
        case = generate_case(rng, share, epochs=epochs)
        case["case_id"] = "%s-%03d" % (prefix, i)
        cases.append(case)
    return cases


def arm_reference(cases):
    """The value the estimator should return for an arm: the estimand on the
    noise-free signal, aggregated across the arm. Never the design setting."""
    values = [c["true_share"] for c in cases if c.get("true_share") is not None]
    if not values:
        return float("nan")
    return float(np.median(values))


def generate_benchmark(seed=42, n_cases=4, epochs=200, arms=ARMS):
    """Every arm of the benchmark, keyed by its drug share."""
    return {
        share: generate_arm(seed=seed + int(round(share * 1000)), share=share,
                            n_cases=n_cases, epochs=epochs,
                            prefix="syn%03d" % int(round(share * 100)))
        for share in arms
    }
