"""How wrong does a model have to be before a gate notices?

The six-decoys check answers "can this gate fail at all". This one prints the curve: a model
that mixes a true concentration response with a time ramp, and a gain error swept upward.
The numbers on the curve are the useful ones - a gate whose flip point sits at the extreme
has only been shown to catch a caricature.
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "audit"))

from tests.test_graded_decoys import AMPLITUDES, WEIGHTS, first_failing, sweep  # noqa: E402


def main():
    by_weight, by_amplitude = sweep()
    gates = sorted(by_weight[1.0])
    print("mix of true response and time ramp (w=1 honest, w=0 pure ramp)")
    print("%-6s %s" % ("w", "  ".join(gates)))
    for weight in WEIGHTS:
        print("%-6.2f %s" % (weight, "  ".join("%s=%s" % (gate, by_weight[weight][gate])
                                               for gate in gates)))
    print()
    print("gain error (honest amplitude 6.0)")
    print("%-6s %s" % ("amp", "  ".join(gates)))
    for amplitude in AMPLITUDES:
        print("%-6.1f %s" % (amplitude, "  ".join("%s=%s" % (gate, by_amplitude[amplitude][gate])
                                                   for gate in gates)))
    print()
    share_flip = first_failing(by_weight, "attributable_share", WEIGHTS)
    lag_flip = first_failing(by_weight, "lag_sensitivity", WEIGHTS)
    amplitude_flip = first_failing(by_amplitude, "amplitude_sign", AMPLITUDES)
    print("flip points: lag_sensitivity w=%s, attributable_share w=%s, amplitude_sign amp=%s"
          % (lag_flip, share_flip, amplitude_flip))
    problems = []
    if lag_flip is None or lag_flip < 0.6:
        problems.append("the lag gate no longer notices a quarter-time-driven model")
    if share_flip is None or share_flip < 0.5:
        problems.append("attributable_share no longer notices a model that is half time-driven")
    if amplitude_flip is None or amplitude_flip > 12.0:
        problems.append("the amplitude gate no longer notices a gain error inside a factor of two")
    for problem in problems:
        print("FAIL: %s" % problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
