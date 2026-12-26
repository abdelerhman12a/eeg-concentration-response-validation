"""Round 15's second half: a band power is only comparable with a matching recording.

Both reviewers asked for the same thing: record the prefilter and the reference, and
refuse to present two runs side by side when that context differs or is missing.
"""
import json

from cnseeg_audit import publish, runschema


def context(**overrides):
    base = {"channel": "EEG Fpz-Cz", "unit": "uV", "microvolts_per_unit": 1.0,
            "sampling_rate_hz": 256.0, "prefilter": "HP:0.1Hz LP:45Hz",
            "transducer": "AgAgCl", "band": "alpha", "relative": False, "epoch_seconds": 4.0,
            "spectral_settings": {"window": "hann", "segment_seconds": 2.0, "overlap": 0.5}}
    base.update(overrides)
    return base


def test_two_runs_with_the_same_acquisition_are_comparable():
    first = {"acquisition": context()}
    second = {"acquisition": context()}
    ok, reasons = runschema.comparable(first, second)
    assert ok is True and reasons == []


def test_a_different_prefilter_makes_two_runs_incomparable():
    ok, reasons = runschema.comparable({"acquisition": context()},
                                       {"acquisition": context(prefilter="HP:1Hz LP:30Hz")})
    assert ok is False
    assert "prefilter differs" in reasons[0]


def test_a_different_band_or_rate_makes_two_runs_incomparable():
    for override in ({"band": "beta"}, {"sampling_rate_hz": 128.0}, {"unit": "mV"}):
        ok, reasons = runschema.comparable({"acquisition": context()},
                                           {"acquisition": context(**override)})
        assert ok is False, override
        assert reasons


def test_a_run_with_no_acquisition_context_is_not_comparable_with_anything():
    ok, reasons = runschema.comparable({"acquisition": context()}, {})
    assert ok is False
    assert "no acquisition context" in reasons[0]


def test_the_report_says_when_there_is_no_acquisition_context():
    md = publish.markdown({"model": {"name": "m"}, "counts": {}, "gates": {}, "summary": {}})
    assert "No acquisition context was recorded" in md
    assert "cannot be compared with another" in md


def test_the_report_prints_the_acquisition_it_has():
    result = {"model": {"name": "m"}, "counts": {}, "gates": {}, "summary": {},
              "acquisition": context()}
    md = publish.markdown(result)
    assert "prefilter: HP:0.1Hz LP:45Hz" in md
    assert "spectral settings" in md
