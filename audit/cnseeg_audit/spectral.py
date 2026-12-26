"""Band power, computed the same way every time, and refused when it is meaningless.

A band power is only comparable with another band power computed the same way: same
window, same segment length, same band edges, same sampling rate. So this module
fixes all four, records them in whatever it returns, and refuses the combinations
that cannot be measured at all.

The refusal that matters: a band whose upper edge is at or above the Nyquist
frequency of the channel. Gamma on a channel sampled at 40 Hz is not a low gamma
band, it is noise folded back by the sampler, and a harness that reported it would
be reporting a number nobody could measure.
"""
from __future__ import annotations

import numpy as np

BANDS = {
    "delta": (0.5, 4.0),
    "theta": (4.0, 8.0),
    "alpha": (8.0, 13.0),
    "beta": (13.0, 30.0),
    "gamma": (30.0, 45.0),
}

# The Welch settings this build uses, and records, because a band power from a
# different segment length is a different quantity.
SEGMENT_SECONDS = 2.0
OVERLAP = 0.5


class SpectralError(Exception):
    """A band power this build will not report."""


def _integrate(y, x):
    """Trapezoid integration, by whichever name this numpy version uses."""
    if hasattr(np, "trapezoid"):
        return float(np.trapezoid(y, x))
    return float(np.trapz(y, x))


def hann(length):
    if length <= 1:
        return np.ones(length)
    n = np.arange(length)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * n / (length - 1))


def welch(x, fs, segment_seconds=SEGMENT_SECONDS, overlap=OVERLAP):
    """One-sided Welch periodogram with a Hann window. Deterministic, numpy only."""
    x = np.asarray(x, dtype=float)
    if fs <= 0:
        raise SpectralError("sampling rate must be positive, this is %r" % fs)
    if not np.all(np.isfinite(x)):
        raise SpectralError("the signal holds a non-finite sample")
    nperseg = int(round(segment_seconds * fs))
    if nperseg < 8:
        raise SpectralError(
            "a %.1fs segment at %g Hz is %d samples, too few for a periodogram; use a longer "
            "segment or a higher sampling rate" % (segment_seconds, fs, nperseg))
    if len(x) < nperseg:
        raise SpectralError(
            "the recording holds %d samples, less than one %.1fs segment (%d samples) at %g Hz"
            % (len(x), segment_seconds, nperseg, fs))
    step = max(1, int(round(nperseg * (1.0 - overlap))))
    window = hann(nperseg)
    scale = 1.0 / (fs * np.sum(window ** 2))
    segments = []
    for start in range(0, len(x) - nperseg + 1, step):
        piece = x[start:start + nperseg]
        piece = (piece - piece.mean()) * window
        spectrum = np.fft.rfft(piece)
        power = (np.abs(spectrum) ** 2) * scale
        if nperseg % 2 == 0:
            power[1:-1] *= 2.0
        else:
            power[1:] *= 2.0
        segments.append(power)
    psd = np.mean(np.array(segments), axis=0)
    freqs = np.fft.rfftfreq(nperseg, d=1.0 / fs)
    return freqs, psd


def band_power(freqs, psd, band, fs):
    """Power in a band, integrated over the bins the band covers."""
    low, high = band
    nyquist = fs / 2.0
    if low < 0:
        raise SpectralError("a band cannot start below 0 Hz")
    if high > nyquist:
        raise SpectralError(
            "the band %g to %g Hz reaches past Nyquist (%.3g Hz) for a channel sampled at %g Hz. "
            "Power above Nyquist is aliased back into the recording, so this band cannot be "
            "measured from this channel and is refused rather than reported."
            % (low, high, nyquist, fs))
    if high <= low:
        raise SpectralError("a band must end above where it starts: %g to %g Hz" % (low, high))
    mask = (freqs >= low) & (freqs < high)
    if not np.any(mask):
        raise SpectralError(
            "no frequency bin falls inside %g to %g Hz at this resolution (%.4g Hz per bin); "
            "use a longer segment" % (low, high, freqs[1] - freqs[0] if len(freqs) > 1 else 0.0))
    return _integrate(psd[mask], freqs[mask])


def spectrum(x, fs, segment_seconds=SEGMENT_SECONDS):
    """Band powers and their share of the total, with the settings that produced them."""
    freqs, psd = welch(x, fs, segment_seconds)
    total = _integrate(psd, freqs)
    absolute = {}
    for name, band in BANDS.items():
        try:
            absolute[name] = band_power(freqs, psd, band, fs)
        except SpectralError as exc:
            absolute[name] = None
            absolute.setdefault("_refused", {})[name] = str(exc)
    refused = absolute.pop("_refused", {})
    relative = {name: (value / total if value is not None and total > 0 else None)
                for name, value in absolute.items()}
    return {
        "absolute": absolute,
        "relative": relative,
        "total_power": total,
        "refused": refused,
        "settings": {
            "window": "hann",
            "segment_seconds": segment_seconds,
            "overlap": OVERLAP,
            "sampling_rate_hz": fs,
            "bins": len(freqs),
        },
    }


def band_series(samples, fs, epoch_seconds, band_name, relative=False):
    """One band power per epoch, computed with the same settings for every epoch."""
    if band_name not in BANDS:
        raise SpectralError(
            "no band called %r; this build has %s" % (band_name, ", ".join(BANDS)))
    per_epoch = int(round(fs * epoch_seconds))
    if per_epoch <= 0:
        raise SpectralError("an epoch of %gs holds no samples at %g Hz" % (epoch_seconds, fs))
    values = np.asarray(samples, dtype=float)
    count = len(values) // per_epoch
    if count == 0:
        raise SpectralError("the recording is shorter than one epoch of %gs" % epoch_seconds)
    out = []
    for index in range(count):
        piece = values[index * per_epoch:(index + 1) * per_epoch]
        result = spectrum(piece, fs)
        if result["refused"].get(band_name):
            raise SpectralError(result["refused"][band_name])
        value = result["relative"][band_name] if relative else result["absolute"][band_name]
        out.append(float(value))
    return out
