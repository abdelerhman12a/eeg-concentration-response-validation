"""Command line: python -m cnseeg.cli run ..."""
import argparse
import json
import os
import sys

from .config import Config
from .run import run
from .report import write_pdf


def _target(s):
    k, _, v = s.partition("=")
    return k, float(v)


def build_parser():
    p = argparse.ArgumentParser(prog="cnseeg", description="Concentration-attributable EEG drug-effect validation")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a validation")
    r.add_argument("--source", required=True, choices=["vitaldb", "csv", "npy", "edf"])
    r.add_argument("--cases", required=True, help="CSV with case_id and split columns")
    r.add_argument("--out", required=True)
    r.add_argument("--cache", default="", help="directory holding .vital files (vitaldb source)")
    r.add_argument("--eeg", default="", help="EEG file for csv/npy/edf sources")
    r.add_argument("--ce", default="", help="CSV with time and concentration")
    r.add_argument("--ce-col", default="ce")
    r.add_argument("--fs", type=float, default=128.0)
    r.add_argument("--ch", default=None, help="EDF channel name")
    r.add_argument("--targets", default="delta,alpha,exponent")
    r.add_argument("--target", action="append", type=_target, default=[],
                   help="pass/fail target, e.g. --target delta=4.40")
    r.add_argument("--target-source", default="", help="where the target comes from; printed in the report")
    r.add_argument("--accept", default="0.5,2.0", help="accept band as a ratio of the target")
    r.add_argument("--fit-split", default="train")
    r.add_argument("--eval-split", default="test")
    r.add_argument("--boot", type=int, default=4000)
    r.add_argument("--pdf", default="")
    r.add_argument("--verdict-on", default="raw", choices=["raw", "emax", "quintile"],
                   help="which estimator carries the pass/fail; it must match the estimand of the target")
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    a.targets = [t.strip() for t in a.targets.split(",") if t.strip()]
    a.target = dict(a.target)
    a.accept = tuple(float(x) for x in a.accept.split(","))
    cfg = Config(boot=a.boot)
    rep = run(a, cfg)
    pdf = a.pdf or os.path.join(a.out, "report.pdf")
    write_pdf(rep, pdf)
    for t, res in rep["results"].items():
        s = res["summary"]
        print("%-9s raw %+.3f | emax %+.3f | quintile %+.3f | attrib/raw %.2f | cases %d"
              % (t, s["raw"]["median"], s["emax"]["median"], s["quintile"]["median"],
                 s["ratio_emax_to_raw"]["median"], s["n_cases"]))
        v = rep["verdicts"].get(t)
        if v and v.get("quintile"):
            prim = v.get("primary_estimator", "raw")
            print("          target %+.3f -> %s (%s ratio %.2f; attributable/raw %.2f)" % (
                v[prim]["target"], "PASS" if v["pass"] else "FAIL", prim, v[prim]["ratio"],
                rep["results"][t]["summary"]["ratio_emax_to_raw"]["median"]))
    print("wrote", os.path.join(a.out, "report.json"), "and", pdf)


if __name__ == "__main__":
    main()
