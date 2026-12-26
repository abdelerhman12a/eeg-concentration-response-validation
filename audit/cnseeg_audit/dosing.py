"""Turn a recording and a dosing record into the harness's epoch table.

The dangerous step in this whole product is the one where a concentration gets
attached to an epoch. It is easy to produce a table that reads as a measured
concentration-response curve and is not one: a concentration interpolated from a
pump log at an epoch midpoint is a model of what the drug level was, not a
measurement of it, and a dosing record that starts after the recording does not
make the missing epochs zero.

So this module does three things and refuses the rest:

- it interpolates concentration only between two recorded dosing points, and
  refuses an epoch whose midpoint falls outside them;
- it refuses to build any epochs at all if the dosing record does not cover the
  recording, and names the first epoch it cannot cover;
- it records, in the output, that the concentration column is interpolated, so a
  reader of the table cannot mistake it for a measured column.

The observed column is the epoch's root-mean-square amplitude in the channel's
own physical units, and the artifact column is the harness's own outlier rule
applied across the case, so an epoch flagged here is the same epoch the gates
would exclude.
"""
from __future__ import annotations

import csv
import os
import stat
from pathlib import Path

import numpy as np

from . import spectral
from .edf import unit_scale
from .metrics import artifact_mask

TIME_NAMES = ("t", "time", "time_s", "t_seconds", "seconds", "elapsed_s")
CONCENTRATION_NAMES = ("ce", "c", "concentration", "conc", "cp", "effect_site_ce")

INTERPOLATED_NOTE = (
    "concentration is linearly interpolated from the dosing record at each epoch midpoint; "
    "it is a model of the drug level, not a measurement of it"
)


class DosingError(Exception):
    """A dosing record or a set of epochs this build will not build."""


def read_dosing(path):
    """[(time, concentration)] from a dosing CSV, validated."""
    path = Path(path)
    if not path.exists():
        raise DosingError("no such dosing file: %s" % path)
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8-sig")))
    if not rows:
        raise DosingError("%s has no rows" % path)
    header = {name.strip().lower(): name for name in rows[0]}
    time_key = next((header[name] for name in TIME_NAMES if name in header), None)
    conc_key = next((header[name] for name in CONCENTRATION_NAMES if name in header), None)
    if time_key is None or conc_key is None:
        raise DosingError(
            "%s needs a time column (%s) and a concentration column (%s); it has %s"
            % (path, ", ".join(TIME_NAMES[:3]), ", ".join(CONCENTRATION_NAMES[:3]),
               ", ".join(rows[0])))
    points = []
    for index, row in enumerate(rows, start=2):
        try:
            time = float(row[time_key])
            concentration = float(row[conc_key])
        except (TypeError, ValueError):
            raise DosingError("%s line %d: a value is not a number" % (path, index))
        if not (np.isfinite(time) and np.isfinite(concentration)):
            raise DosingError("%s line %d: a value is inf or nan" % (path, index))
        if concentration < 0:
            raise DosingError("%s line %d: concentration is negative (%r)" % (path, index, concentration))
        points.append((time, concentration))
    if len(points) < 2:
        raise DosingError("%s has %d dosing points; interpolation needs at least 2" % (path, len(points)))
    times = [point[0] for point in points]
    if any(later <= earlier for earlier, later in zip(times, times[1:])):
        raise DosingError(
            "%s: dosing times are not strictly increasing. Sorting them here would attach the "
            "wrong concentration to every epoch after the disorder, so the file is refused." % path)
    return points


MAX_INTERIOR_GAP_SECONDS = None


def interpolate(points, t, max_gap_seconds=MAX_INTERIOR_GAP_SECONDS):
    """Concentration at t, only between recorded points. Outside them, refuse."""
    if t < points[0][0] or t > points[-1][0]:
        raise DosingError(
            "no dosing record covers t=%.3fs: the record runs from %.3fs to %.3fs. Extrapolating "
            "would invent a concentration, so the epoch is refused."
            % (t, points[0][0], points[-1][0]))
    for (t0, c0), (t1, c1) in zip(points, points[1:]):
        if t0 <= t <= t1:
            if t1 == t0:
                return c0
            if max_gap_seconds is not None and (t1 - t0) > max_gap_seconds:
                raise DosingError(
                    "the dosing record has a %.1fs gap between t=%.3fs and t=%.3fs, longer than "
                    "the %.1fs allowed. Interpolating across it would draw a straight line through "
                    "a period nobody recorded, so t=%.3fs is refused."
                    % (t1 - t0, t0, t1, max_gap_seconds, t))
            return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
    return points[-1][1]


def build_epochs(samples, sampling_rate_hz, dosing_points, epoch_seconds, case_id,
                 allow_tail=False, max_gap_seconds=MAX_INTERIOR_GAP_SECONDS,
                 band=None, relative=False):
    """One row per epoch: the harness epoch table, with the interpolated concentration."""
    if epoch_seconds <= 0:
        raise DosingError("epoch length must be positive")
    per_epoch = int(round(sampling_rate_hz * epoch_seconds))
    if per_epoch < 2:
        raise DosingError(
            "an epoch of %gs at %g Hz holds %d sample(s); at least 2 are needed to measure anything"
            % (epoch_seconds, sampling_rate_hz, per_epoch))
    values = np.asarray(samples, dtype=float)
    if not np.all(np.isfinite(values)):
        raise DosingError("the channel holds a non-finite sample; refusing to average it")
    count = len(values) // per_epoch
    remainder = len(values) - count * per_epoch
    if remainder and not allow_tail:
        raise DosingError(
            "the recording holds %d samples, which is %d whole epochs of %d samples and a further "
            "%d samples (%.3fs) that no epoch covers. Dropping them silently would hide part of the "
            "recording, so the table is refused; pass allow_tail to drop them deliberately."
            % (len(values), count, per_epoch, remainder, remainder / sampling_rate_hz))
    if count == 0:
        raise DosingError(
            "the recording holds %d samples, less than one epoch of %d" % (len(values), per_epoch))
    if band:
        # A band power is comparable only with one computed the same way, so every
        # epoch goes through the same fixed settings.
        observed = np.array(spectral.band_series(values, sampling_rate_hz, epoch_seconds, band, relative))
    else:
        observed = np.array([float(np.sqrt(np.mean(values[i * per_epoch:(i + 1) * per_epoch] ** 2)))
                             for i in range(count)])
    # Cover the recording before building any row: the first epoch without a recorded
    # concentration is a clearer refusal than whichever interpolation happens to fail first.
    last_midpoint = (count - 0.5) * epoch_seconds
    if last_midpoint > dosing_points[-1][0] or 0.5 * epoch_seconds < dosing_points[0][0]:
        raise DosingError(
            "the dosing record covers %.3fs to %.3fs but the recording's epochs run from %.3fs to "
            "%.3fs. Epochs outside the record would carry invented concentrations, so no table is "
            "built." % (dosing_points[0][0], dosing_points[-1][0], 0.5 * epoch_seconds, last_midpoint))
    keep = artifact_mask(observed)
    rows = []
    for index in range(count):
        midpoint = (index + 0.5) * epoch_seconds
        rows.append({
            "case_id": case_id,
            "t": round(index * epoch_seconds, 6),
            "ce": round(interpolate(dosing_points, midpoint, max_gap_seconds), 6),
            "observed": round(observed[index], 6),
            "artifact": 0 if keep[index] else 1,
        })
    return rows


def acquisition_context(data, band=None, relative=False, epoch_seconds=None, sources=None):
    """What a later reader needs before comparing this table with another."""
    header = data["header"]
    signal = next((row for row in header["signals"] if row["label"] == data["channel"]), {})
    return {
        "channel": data["channel"],
        "unit": ("uV" if data.get("converted_from") else data["physical_dimension"]),
        "converted_from": data.get("converted_from"),
        "microvolts_per_unit": unit_scale(data["physical_dimension"]),
        "sampling_rate_hz": data["sampling_rate_hz"],
        "prefilter": signal.get("prefilter") or "not stated",
        "transducer": signal.get("transducer") or "not stated",
        "record_duration_seconds": header["record_duration_seconds"],
        "band": band,
        "relative": bool(relative),
        "epoch_seconds": epoch_seconds,
        "spectral_settings": ({"window": "hann", "segment_seconds": spectral.SEGMENT_SECONDS,
                               "overlap": spectral.OVERLAP} if band else None),
        "concentration": "interpolated from a dosing record at each epoch midpoint",
        # The raw files, not only the table built from them: a hash chain that starts at
        # the intermediate says nothing about the recording it came from.
        "sources": list(sources or []),
    }


def write_table(rows, path):
    """Write the epoch table so a failure never leaves a half-written file behind.

    A table written straight over its destination destroys the previous one the moment
    the write starts: a full disk or a killed process leaves a truncated file where a
    customer's last good result used to be. The bytes go to a temporary file beside the
    destination first, and only a complete table is renamed into place.

    Two things a naive rename gets wrong, and a customer notices: renaming onto a symlink
    replaces the link with a regular file and leaves its target stale, and the rename
    carries the temporary file's permissions, so a table the customer had made private
    comes back world-readable. The link is followed and the destination's mode is kept.
    """
    path = Path(path)
    destination = path.resolve() if path.is_symlink() else path
    mode = stat.S_IMODE(destination.stat().st_mode) if destination.exists() else None
    temporary = destination.with_name(destination.name + ".part")
    try:
        with temporary.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["case_id", "t", "ce", "observed", "artifact"])
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, destination)
        # a rename that has not reached the directory is not durable across a power loss
        directory = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return path


def timing_sensitivity(rows, points, uncertainty_seconds, tolerance_fraction=0.01):
    """How much would the concentration attached to each epoch move if the clock were off?

    The recording's clock and the pump's clock are two different clocks. A dosing record
    shifted by a minute still covers the recording, still interpolates cleanly, and still
    produces a believable concentration-response curve - with every epoch attached to the
    wrong concentration. The harness cannot know the offset, so it is told the
    uncertainty and reports what that uncertainty would move.
    """
    if not uncertainty_seconds or uncertainty_seconds <= 0:
        raise DosingError("a clock uncertainty must be a positive number of seconds")
    concentrations = [row["ce"] for row in rows]
    span = (max(concentrations) - min(concentrations)) if concentrations else 0.0
    tolerance = abs(span) * tolerance_fraction
    report = {
        "clock_uncertainty_seconds": uncertainty_seconds,
        "concentration_span": span,
        "tolerance": tolerance,
        "shifts": {},
    }
    sensitive = False
    for shift in (-uncertainty_seconds, uncertainty_seconds):
        moved = 0
        uncovered = 0
        worst = 0.0
        shifted_points = [(t + shift, c) for t, c in points]
        for row in rows:
            try:
                shifted = interpolate(shifted_points, row["t"])
            except DosingError:
                uncovered += 1
                continue
            change = abs(shifted - row["ce"])
            worst = max(worst, change)
            if change > tolerance:
                moved += 1
        report["shifts"]["%+g" % shift] = {
            "epochs_moved": moved,
            "uncovered_epochs": uncovered,
            "worst_change": worst,
        }
        if moved or uncovered:
            sensitive = True
    report["sensitive"] = sensitive
    return report
