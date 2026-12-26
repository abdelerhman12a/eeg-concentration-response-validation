"""Read an EDF/EDF+ file without inventing anything.

Two rules, and both come from the same failure mode: a reader that silently
guesses turns a recording into a plausible wrong number.

1. Read the header the file actually declares, and refuse a file whose declared
   sizes do not match its bytes. A truncated file must say so, not produce a
   short epoch table.
2. Never invent concentration. An EEG file carries voltages; the
   concentration-response gates need a concentration at every epoch. Without a
   dosing source this module reports what the file contains and says the gates
   cannot run, rather than filling a column.

Only the parts of EDF this harness needs are read: the fixed header, the
per-signal headers, and int16 samples scaled into physical units.
"""
from __future__ import annotations

import struct
from pathlib import Path

HEADER_BYTES = 256
SIGNAL_HEADER_BYTES = 256
INT16 = 2

NO_CONCENTRATION = (
    "This file carries EEG signals and no concentration, so the concentration-response "
    "gates cannot run on it. Supply the dosing record for the same recording; the harness "
    "will not fill a concentration column itself."
)


# A voltage in the file's own unit, and what one of those units is in microvolts.
# A microvolt channel read as millivolts is a 60 dB error that no gate would catch.
UNIT_TO_MICROVOLTS = {
    "uv": 1.0, "\u00b5v": 1.0, "\u03bcv": 1.0, "microvolt": 1.0, "microvolts": 1.0,
    "mv": 1000.0, "millivolt": 1000.0, "millivolts": 1000.0,
    "v": 1000000.0, "volt": 1000000.0, "volts": 1000000.0,
}

DISCONTINUOUS = (
    "This is a discontinuous recording (EDF+D): its data records are not guaranteed to be "
    "contiguous, and any gap is described by annotations this reader does not yet apply. "
    "Epochs built from it would be mis-timed, so it is refused rather than read as if continuous."
)


class EdfError(Exception):
    """A file this reader will not interpret."""


def _text(raw):
    return raw.decode("latin-1").strip().rstrip("\x00").strip()


def _number(raw, what):
    text = _text(raw)
    try:
        return float(text)
    except ValueError:
        raise EdfError("%s is not a number in this header: %r" % (what, text))


def _integer(raw, what):
    value = _number(raw, what)
    if value != int(value):
        raise EdfError("%s must be a whole number in this header: %r" % (what, value))
    return int(value)


def read_header(path):
    """Parse the fixed header and the per-signal headers."""
    path = Path(path)
    if not path.exists():
        raise EdfError("no such file: %s" % path)
    size = path.stat().st_size
    with open(path, "rb") as handle:
        fixed = handle.read(HEADER_BYTES)
        if len(fixed) < HEADER_BYTES:
            raise EdfError("the file is shorter than one EDF header block (%d bytes)" % len(fixed))
        version = _text(fixed[0:8])
        patient = _text(fixed[8:88])
        recording = _text(fixed[88:168])
        start_date = _text(fixed[168:176])
        start_time = _text(fixed[176:184])
        header_bytes = _integer(fixed[184:192], "header_bytes")
        reserved = _text(fixed[192:236])
        n_records = _integer(fixed[236:244], "record count")
        record_duration = _number(fixed[244:252], "record duration")
        n_signals = _integer(fixed[252:256], "signal count")

        if version not in ("0", "1", ""):
            raise EdfError("unsupported EDF version %r" % version)
        if n_signals <= 0:
            raise EdfError("this header declares %d signals" % n_signals)
        expected_header = HEADER_BYTES * (n_signals + 1)
        if header_bytes != expected_header:
            raise EdfError(
                "this header declares %d bytes of header for %d signals; EDF requires exactly %d. "
                "A reader that trusted the file here would read samples from the wrong offset."
                % (header_bytes, n_signals, expected_header))
        if n_records < 0:
            raise EdfError(
                "this header declares %d records, which EDF uses for a recording whose length was "
                "never fixed (a file that was not closed properly). The number of epochs cannot be "
                "taken from the header, so the file is refused rather than read as if it ended "
                "where the writer stopped." % n_records)
        if record_duration <= 0:
            raise EdfError("record duration must be positive, this header says %r" % record_duration)

        raw_signals = handle.read(SIGNAL_HEADER_BYTES * n_signals)
        if len(raw_signals) < SIGNAL_HEADER_BYTES * n_signals:
            raise EdfError("the file ends inside the signal headers")

    signals = []
    for index in range(n_signals):
        block = raw_signals[index * SIGNAL_HEADER_BYTES:(index + 1) * SIGNAL_HEADER_BYTES]
        label = _text(block[0:16])
        phys_min = _number(block[104:112], "physical minimum of %s" % label)
        phys_max = _number(block[112:120], "physical maximum of %s" % label)
        dig_min = _number(block[120:128], "digital minimum of %s" % label)
        dig_max = _number(block[128:136], "digital maximum of %s" % label)
        n_samples = _integer(block[216:224], "samples per record of %s" % label)
        signals.append({
            "index": index,
            "label": label,
            "transducer": _text(block[16:96]),
            "physical_dimension": _text(block[96:104]),
            "physical_min": phys_min,
            "physical_max": phys_max,
            "digital_min": dig_min,
            "digital_max": dig_max,
            "prefilter": _text(block[136:216]),
            "samples_per_record": n_samples,
            "is_annotation": label == "EDF Annotations",
        })

    samples_per_record = sum(signal["samples_per_record"] for signal in signals)
    declared_data = n_records * samples_per_record * INT16
    actual_data = size - header_bytes
    if actual_data != declared_data:
        raise EdfError(
            "this file declares %d records of %d samples (%d bytes of data) but holds %d bytes "
            "after the header. Truncated or padded files are refused: the epoch count would be a "
            "guess." % (n_records, samples_per_record, declared_data, actual_data))

    return {
        "path": str(path),
        "version": version,
        "patient": patient,
        "recording": recording,
        "start_date": start_date,
        "start_time": start_time,
        "reserved": reserved,
        "header_bytes": header_bytes,
        "records": n_records,
        "record_duration_seconds": record_duration,
        "duration_seconds": n_records * record_duration,
        "signals": signals,
        "annotation_channel": any(signal["is_annotation"] for signal in signals),
        "discontinuous": reserved.upper().startswith("EDF+D"),
        "bytes": size,
    }


def channel_names(header):
    return [signal["label"] for signal in header["signals"] if not signal["is_annotation"]]


def unit_scale(unit):
    """How many microvolts one of this file's units is, or None if the unit is not a voltage."""
    return UNIT_TO_MICROVOLTS.get((unit or "").strip().lower())


def read_channel(path, channel, microvolts=False):
    """Physical values of one channel, in file order, with the header's own scaling.

    With microvolts=True the values are converted to microvolts when the header's unit is
    a voltage, so two recordings of the same signal written in uV and mV give the same
    numbers. A reader that accepted both units without converting would report a band
    power 10^6 times larger from one of them and look entirely plausible doing it.
    """
    header = read_header(path)
    match = None
    for signal in header["signals"]:
        if signal["is_annotation"]:
            continue
        if signal["label"] == channel:
            match = signal
            break
    if match is None:
        if channel.isdigit() and int(channel) < len(header["signals"]):
            match = header["signals"][int(channel)]
        else:
            raise EdfError(
                "this file has no channel %r; it has %s"
                % (channel, ", ".join(channel_names(header)) or "none"))
    if header["discontinuous"]:
        raise EdfError(DISCONTINUOUS)
    if match["digital_max"] == match["digital_min"]:
        raise EdfError(
            "channel %r declares digital minimum equal to digital maximum, so no physical value "
            "can be computed from it" % match["label"])

    gain = (match["physical_max"] - match["physical_min"]) / (match["digital_max"] - match["digital_min"])
    samples = []
    per_record = sum(signal["samples_per_record"] for signal in header["signals"])
    with open(path, "rb") as handle:
        handle.seek(header["header_bytes"])
        for _record in range(header["records"]):
            block = handle.read(per_record * INT16)
            offset = sum(signal["samples_per_record"] for signal in header["signals"][:match["index"]])
            count = match["samples_per_record"]
            values = struct.unpack("<%dh" % count, block[offset * INT16:(offset + count) * INT16])
            samples.extend(match["physical_min"] + (value - match["digital_min"]) * gain for value in values)
    converted_from = None
    if microvolts:
        scale = unit_scale(match["physical_dimension"])
        if scale is None:
            raise EdfError(
                "channel %r is in %r, which is not a voltage this build can convert to "
                "microvolts" % (match["label"], match["physical_dimension"] or "no unit"))
        if scale != 1.0:
            samples = [value * scale for value in samples]
            converted_from = match["physical_dimension"]
    return {
        "channel": match["label"],
        "converted_from": converted_from,
        "physical_dimension": match["physical_dimension"],
        "sampling_rate_hz": match["samples_per_record"] / header["record_duration_seconds"],
        "samples": samples,
        "header": header,
    }


def describe(path, channel=None):
    """What the file contains, and what the harness can and cannot do with it."""
    header = read_header(path)
    out = {
        "path": header["path"],
        "records": header["records"],
        "record_duration_seconds": header["record_duration_seconds"],
        "duration_seconds": header["duration_seconds"],
        "channels": channel_names(header),
        "annotation_channel": header["annotation_channel"],
        "start": ("%s %s" % (header["start_date"], header["start_time"])).strip(),
    }
    if channel:
        data = read_channel(path, channel)
        samples = data["samples"]
        out["channel"] = {
            "label": data["channel"],
            "unit": data["physical_dimension"],
            "sampling_rate_hz": data["sampling_rate_hz"],
            "samples": len(samples),
            "minimum": min(samples) if samples else None,
            "maximum": max(samples) if samples else None,
            "mean": (sum(samples) / len(samples)) if samples else None,
        }
    out["discontinuous"] = header["discontinuous"]
    if channel and out.get("channel"):
        unit = out["channel"]["unit"]
        scale = unit_scale(unit)
        out["channel"]["microvolts_per_unit"] = scale
        if scale is None:
            out["channel"]["unit_note"] = (
                "the unit %r is not a voltage this build can convert, so band power from this "
                "channel cannot be compared with any other recording" % (unit or "unstated"))
        elif scale != 1.0:
            out["channel"]["unit_note"] = (
                "this channel is in %s; one %s is %g microvolts, and band power differs by that "
                "factor squared if it is not converted" % (unit, unit, scale))
    out["concentration"] = None
    out["concentration_note"] = NO_CONCENTRATION
    out["gates_runnable"] = False
    if header["discontinuous"]:
        out["discontinuous_note"] = DISCONTINUOUS
    return out
