"""The report check must be able to fail.

Round 5 of the council made the point that a check which only looks for a number
anywhere in the document passes when the number is swapped with another one that
is also in the document. These tests mutate a copy of the report and require the
check to notice.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]          # the repository root
CHECK = ROOT / "checks" / "check_report_numbers.py"
REPORT = ROOT / "report" / "report.md"


def run(report_path):
    return subprocess.run([sys.executable, str(CHECK), "--report", str(report_path)],
                          capture_output=True, text=True)


@pytest.fixture()
def corrected(tmp_path):
    """A copy with the one open finding corrected, so the baseline passes."""
    path = tmp_path / "report.md"
    text = REPORT.read_text().replace("**23 to 37 per cent**", "**23 to 36 per cent**")
    path.write_text(text)
    return path


def test_the_corrected_copy_passes(corrected):
    proc = run(corrected)
    assert proc.returncode == 0, proc.stdout


def test_the_real_report_passes_after_the_v1_5_correction():
    proc = run(REPORT)
    assert proc.returncode == 0, proc.stdout
    assert "23 to 36 per cent" in proc.stdout


def test_swapping_two_numbers_in_the_same_table_is_caught(corrected):
    text = corrected.read_text()
    text = text.replace("| CBraMod frozen probe | 0.608 |", "| CBraMod frozen probe | 0.553 |")
    text = text.replace("| Four band powers, same probe | 0.553 |", "| Four band powers, same probe | 0.608 |")
    corrected.write_text(text)
    proc = run(corrected)
    assert proc.returncode != 0, "a swap inside the table must not pass"
    assert "CBraMod" in proc.stdout


def test_a_one_hundredth_change_is_caught(corrected):
    corrected.write_text(corrected.read_text().replace("observed **4.40 dB**", "observed **4.41 dB**"))
    assert run(corrected).returncode != 0


def test_a_number_moved_to_another_sentence_is_caught(corrected):
    text = corrected.read_text()
    text = text.replace("Shortfall **28.0x** (IQR 20.3-40.3)", "Shortfall **28.0x** (IQR 10.7-16.7)")
    corrected.write_text(text)
    proc = run(corrected)
    assert proc.returncode != 0
    assert "20.3-40.3" in proc.stdout
