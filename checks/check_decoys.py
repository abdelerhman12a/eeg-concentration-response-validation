"""Which gate catches which wrong model, printed on every full run.

A gate that has never been shown to fail is a claim, not a check. This prints the decoy
table and fails the run if the honest model does not pass or a decoy slips through.
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "audit"))

from tests.test_adversarial_decoys import statuses  # noqa: E402

CAUGHT_BY = {"wrong_gain": "amplitude_sign", "time_ramp": "attributable_share",
             "noise": "amplitude_sign", "null": "amplitude_sign"}
KNOWN_LIMITATION = "phase_shift"


def main():
    table = statuses()
    gates = sorted(table["honest"])
    print("%-12s %s" % ("decoy", "  ".join(gates)))
    for name, row in table.items():
        print("%-12s %s" % (name, "  ".join("%s=%s" % (gate, row[gate]) for gate in gates)))
    problems = []
    if set(table["honest"].values()) != {"pass"}:
        problems.append("the honest model did not pass every gate")
    for name, gate in CAUGHT_BY.items():
        if table[name].get(gate) != "fail":
            problems.append("%s was expected to fail %s and did not" % (name, gate))
    if set(table[KNOWN_LIMITATION].values()) == {"pass"}:
        print("note: the lagged decoy still passes every gate; that limitation is documented "
              "and xfailed in the suite")
    for problem in problems:
        print("FAIL: %s" % problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
