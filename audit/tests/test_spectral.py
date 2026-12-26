"""Round 15's tests: a band power that cannot be measured is refused, not reported.

The one that matters most: `test_a_band_above_nyquist_is_refused`. Reporting gamma
from a channel sampled at 40 Hz would be reporting aliased noise as a brain rhythm.
"""
import numpy as np
import pytest

from cnseeg_audit import dosing, spectral


def sine(freq, fs, seconds, amplitude=1.0):
    t = np.arange(0, seconds, 1.0 / fs)
    return amplitude * np.sin(2 * np.pi * freq * t)


def test_a_ten_hertz_sine_lands_in_alpha(tmp_path):
    result = spectral.spectrum(sine(10.0, 100.0, 10.0), 100.0)
    assert result["relative"]["alpha"] > 0.95
    assert result["relative"]["beta"] < 0.05
    assert result["absolute"]["alpha"] == pytest.approx(0.5, rel=0.05)


def test_total_power_matches_the_variance(tmp_path):
    """Parseval, so a scaling mistake in the window or the bins shows up here."""
    rng = np.random.default_rng(3)
    x = rng.normal(0.0, 2.0, 2000)
    result = spectral.spectrum(x, 100.0)
    assert result["total_power"] == pytest.approx(float(np.var(x)), rel=0.1)


def test_a_band_above_nyquist_is_refused():
    result = spectral.spectrum(sine(10.0, 40.0, 10.0), 40.0)
    assert result["absolute"]["gamma"] is None
    assert "past Nyquist" in result["refused"]["gamma"]
    with pytest.raises(spectral.SpectralError) as exc:
        spectral.band_series(sine(10.0, 40.0, 10.0), 40.0, 4.0, "gamma")
    assert "cannot be measured" in str(exc.value)


def test_a_recording_shorter_than_one_segment_is_refused():
    with pytest.raises(spectral.SpectralError) as exc:
        spectral.welch(sine(10.0, 100.0, 0.5), 100.0, segment_seconds=2.0)
    assert "less than one" in str(exc.value)


def test_a_non_finite_sample_is_refused():
    x = sine(10.0, 100.0, 4.0)
    x[3] = float("nan")
    with pytest.raises(spectral.SpectralError):
        spectral.welch(x, 100.0)


def test_the_same_epoch_gives_the_same_number_twice():
    x = sine(10.0, 100.0, 4.0)
    first = spectral.band_series(x, 100.0, 4.0, "alpha")
    second = spectral.band_series(x, 100.0, 4.0, "alpha")
    assert first == second


def test_an_unknown_band_is_named_in_the_refusal():
    with pytest.raises(spectral.SpectralError) as exc:
        spectral.band_series(sine(10.0, 100.0, 4.0), 100.0, 4.0, "sigma")
    assert "no band called 'sigma'" in str(exc.value)


def test_the_epoch_table_can_measure_a_band_instead_of_amplitude(tmp_path):
    fs = 100.0
    x = sine(10.0, fs, 20.0)
    points = dosing.read_dosing(_dosing(tmp_path, [(0, 1.0), (20, 1.0)]))
    rows = dosing.build_epochs(x, fs, points, 4.0, "c1", band="alpha")
    assert len(rows) == 5
    assert all(row["observed"] > 0.4 for row in rows)
    plain = dosing.build_epochs(x, fs, points, 4.0, "c1")
    assert all(row["observed"] == pytest.approx(0.7071, rel=0.02) for row in plain)


def test_the_epoch_table_says_which_measure_it_used(tmp_path):
    fs = 100.0
    x = sine(10.0, fs, 20.0)
    points = dosing.read_dosing(_dosing(tmp_path, [(0, 1.0), (20, 1.0)]))
    rows = dosing.build_epochs(x, fs, points, 4.0, "c1", band="alpha", relative=True)
    assert all(0.9 < row["observed"] <= 1.0 for row in rows)


def _dosing(tmp_path, rows):
    path = tmp_path / "d.csv"
    path.write_text("time_s,concentration\n" + "\n".join("%s,%s" % row for row in rows) + "\n")
    return path


@pytest.mark.parametrize("fs", [128.0, 256.0, 512.0])
def test_a_twenty_microvolt_sine_gives_two_hundred_microvolts_squared_at_every_rate(fs):
    """Both reviewers' acceptance test, at three sampling rates.

    A 20 uV-peak sine carries 200 uV^2 of power. If the window normalisation, the
    one-sided doubling or the sample-based segmentation were wrong, this would not
    land at 200 at every rate.
    """
    x = 20.0 * sine(10.0, fs, 60.0)
    result = spectral.spectrum(x, fs)
    assert result["absolute"]["alpha"] == pytest.approx(200.0, rel=0.01)
    for name in ("delta", "theta", "beta", "gamma"):
        assert (result["absolute"][name] or 0.0) < 0.2, name
    assert result["relative"]["alpha"] > 0.99


def test_gamma_is_refused_on_a_channel_sampled_at_64_hz():
    with pytest.raises(spectral.SpectralError) as exc:
        spectral.band_series(sine(10.0, 64.0, 10.0), 64.0, 4.0, "gamma")
    assert "Nyquist" in str(exc.value)


def _edf_file(path, unit, phys, fs=100.0, seconds=20.0, freq=10.0):
    """A one-channel EDF whose physical range is set to the unit asked for."""
    import struct
    values = 20.0 * np.sin(2 * np.pi * freq * np.arange(0, seconds, 1.0 / fs))
    if unit == "mV":
        values = values / 1000.0
    per_record = len(values)

    def pad(text, width):
        return text.encode("latin-1")[:width].ljust(width, b" ")

    header = (pad("0", 8) + pad("X X X X", 80) + pad("start", 80) + pad("01.01.26", 8)
              + pad("00.00.00", 8) + pad("512", 8) + pad("", 44) + pad("1", 8)
              + pad(str(per_record / fs), 8) + pad("1", 4))
    block = (pad("EEG Fpz-Cz", 16) + pad("AgAg", 80) + pad(unit, 8)
             + pad(str(phys[0]), 8) + pad(str(phys[1]), 8)
             + pad("-32768", 8) + pad("32767", 8) + pad("", 80)
             + pad(str(per_record), 8) + pad("", 32))
    gain = (phys[1] - phys[0]) / (32767 + 32768)
    digital = [max(-32768, min(32767, int(round(value / gain)))) for value in values]
    with open(path, "wb") as handle:
        handle.write(header + block + struct.pack("<%dh" % per_record, *digital))
    return path


def test_a_millivolt_recording_measures_the_same_as_a_microvolt_one():
    """The same signal written in uV and in mV must give the same band power in uV^2."""
    from cnseeg_audit import edf

    path_uv = _edf_file("/tmp/_uv.edf", unit="uV", phys=(-100.0, 100.0))
    path_mv = _edf_file("/tmp/_mv.edf", unit="mV", phys=(-0.1, 0.1))
    uv = edf.read_channel(path_uv, "EEG Fpz-Cz", microvolts=True)
    mv = edf.read_channel(path_mv, "EEG Fpz-Cz", microvolts=True)
    assert mv["converted_from"] == "mV"
    power_uv = spectral.spectrum(uv["samples"], uv["sampling_rate_hz"])["absolute"]["alpha"]
    power_mv = spectral.spectrum(mv["samples"], mv["sampling_rate_hz"])["absolute"]["alpha"]
    assert power_uv == pytest.approx(power_mv, rel=1e-9)
    raw_mv = edf.read_channel(path_mv, "EEG Fpz-Cz")["samples"]
    assert max(raw_mv) < 1.0  # unconverted, the same signal is a thousand times smaller


def test_a_channel_whose_unit_is_not_a_voltage_is_refused_when_conversion_is_asked():
    from cnseeg_audit import edf
    path = _edf_file("/tmp/_odd.edf", unit="bananas", phys=(-100.0, 100.0))
    with pytest.raises(edf.EdfError) as exc:
        edf.read_channel(path, "EEG Fpz-Cz", microvolts=True)
    assert "not a voltage" in str(exc.value)
