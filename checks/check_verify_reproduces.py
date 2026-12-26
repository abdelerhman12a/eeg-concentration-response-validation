"""A run, re-executed. This is the check that the harness can be checked.

It generates a run in a temporary directory, verifies it reproduces, then edits
one recorded number and one recorded verdict and requires verify to catch both
by name. A verifier that always says yes would pass the first half and fail the
second, which is the point of doing both here.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILURES = []


def cli(*args, expect=0):
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + list(args),
                          cwd=str(ROOT / "audit"), capture_output=True, text=True)
    if expect is not None and proc.returncode != expect:
        FAILURES.append("cnseeg-audit %s exited %d (wanted %d): %s"
                        % (" ".join(args), proc.returncode, expect, proc.stderr.strip()[:400]))
    return proc


def main():
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run"
        cli("demo", "--out", str(run))
        ok = cli("verify", "--run-dir", str(run), "--json")
        try:
            report = json.loads(ok.stdout)
        except ValueError:
            FAILURES.append("verify did not print JSON")
            report = {}
        if not report.get("reproduced"):
            FAILURES.append("a fresh run did not reproduce: %s" % report.get("drift"))

        result = json.loads((run / "gates.json").read_text())
        gate = sorted(result["gates"])[0]
        result["gates"][gate]["status"] = "fail" if result["gates"][gate]["status"] != "fail" else "pass"
        (run / "gates.json").write_text(json.dumps(result))
        caught = cli("verify", "--run-dir", str(run), "--json", expect=1)
        try:
            drift = [d["field"] for d in json.loads(caught.stdout)["drift"]]
        except ValueError:
            drift = []
        if "gates.%s.status" % gate not in drift:
            FAILURES.append("a flipped verdict was not caught: %s" % drift)

        # a number this time
        shutil.rmtree(run)
        cli("demo", "--out", str(run))
        result = json.loads((run / "gates.json").read_text())
        key = sorted(result["gates"][gate]["metrics"])[0]
        value = result["gates"][gate]["metrics"][key]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            result["gates"][gate]["metrics"][key] = float(value) + 1e-3
            (run / "gates.json").write_text(json.dumps(result))
            caught = cli("verify", "--run-dir", str(run), "--json", expect=1)
            try:
                drift = [d["field"] for d in json.loads(caught.stdout)["drift"]]
            except ValueError:
                drift = []
            if "gates.%s.metrics.%s" % (gate, key) not in drift:
                FAILURES.append("an edited number was not caught: %s" % drift)

        print("  verified a fresh run reproduces, and that an edited verdict and an edited "
              "number are both named")

    if FAILURES:
        for failure in FAILURES:
            print("  FAIL: %s" % failure)
        return 1
    print("  PASS: verify reproduces a run and catches an edited verdict and number")
    return 0


if __name__ == "__main__":
    sys.exit(main())
